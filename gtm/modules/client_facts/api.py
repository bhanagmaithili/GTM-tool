"""Approved client facts (Marketing): a number or claim per customer with its source, approved by someone other than its author. Nothing is sent from here."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.client_facts import service
from gtm.modules.client_facts.models import ClientFactRecord as Record
from gtm.modules.client_facts.schemas import (
    ClientFact, ClientFactChange, ClientFactCreate, ClientFactDetail, CustomerRef, Retire, Status, StudioFacts, UseCheck, UseCheckRequest,
)  # fmt: skip
from gtm.modules.marketing.tables import companies
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/client-facts", tags=["client-facts"])


@router.get("", response_model=list[ClientFact])
async def list_client_facts(session: DbSession, actor: CurrentActor, account_id: uuid.UUID | None = None, status: Status | None = None) -> list[ClientFact]:
    """Every recorded fact, newest change first. An approved fact past its end date reads 'expired'."""
    service.require_marketing(actor)
    query = select(Record).order_by(Record.updated_at.desc(), Record.id).limit(500)
    if account_id:
        query = query.where(Record.account_id == account_id)
    if status:
        query = query.where(Record.status == status)
    return await service.items(session, list((await session.scalars(query)).all()))


@router.get("/customers", response_model=list[CustomerRef])
async def list_fact_customers(session: DbSession, actor: CurrentActor, q: Annotated[str, Query(max_length=100)] = "") -> list[CustomerRef]:
    """Customer accounts (a live Closed Won deal) to record a fact against, by name."""
    service.require_marketing(actor)
    query = select(companies.c.id, companies.c.name).where(companies.c.deleted_at.is_(None)).order_by(companies.c.name).limit(300)
    if q.strip():
        query = query.where(companies.c.name.ilike(f"%{q.strip()}%"))
    rows = (await session.execute(query)).all()
    mine = await service.customer_ids(session, {r.id for r in rows})
    return [CustomerRef(id=r.id, name=r.name) for r in rows if r.id in mine][:50]


@router.get("/for-studio", response_model=StudioFacts)
async def get_facts_for_studio(account_id: uuid.UUID, session: DbSession, actor: CurrentActor, confirmed_only: bool = True) -> StudioFacts:
    """What a Studio run receives for one customer: by default only approved (confirmed) facts. Pass confirmed_only=false to also get unconfirmed ones, each labelled UNCONFIRMED and never to be presented as approved."""
    service.require_marketing(actor)
    row = (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id == account_id, companies.c.deleted_at.is_(None)))).first()
    if row is None:
        raise NotFound("That account doesn't exist.")
    return StudioFacts(account=CustomerRef(id=row.id, name=row.name), facts=await service.for_studio(session, account_id, confirmed_only))


@router.post("/use-check", response_model=UseCheck)
async def check_facts_for_use(body: UseCheckRequest, session: DbSession, actor: CurrentActor) -> UseCheck:
    """May content use these facts? Only approved, unexpired ones pass; each failure says why. (Content approval asks this.)"""
    service.require_marketing(actor)
    return await service.use_check(session, body.fact_ids)


@router.post("", response_model=ClientFactDetail, status_code=201)
async def create_client_fact(body: ClientFactCreate, session: DbSession, actor: CurrentActor) -> ClientFactDetail:
    """Record a fact as a draft: it can't be used until someone else approves it."""
    service.require_marketing(actor)
    await service.need_customer(session, body.account_id)
    await service.need_user(session, body.approver_id)
    now = utc_now_naive()
    fact = Record(
        id=uuid.uuid4(), account_id=body.account_id, kind=body.kind, claim=body.claim.strip(), value=service.tidy(body.value), source_url=service.tidy(body.source_url),
        approver_id=body.approver_id, expires_on=body.expires_on, notes=service.tidy(body.notes), status="draft", created_by_id=actor.user_id, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(fact)
    await session.flush()
    service.log(session, fact, actor, "created", f"{body.kind}: {fact.claim[:100]}")
    await session.commit()
    return await service.detail(session, fact)


@router.get("/{fact_id}", response_model=ClientFactDetail)
async def get_client_fact(fact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ClientFactDetail:
    service.require_marketing(actor)
    return await service.detail(session, await service.get(session, fact_id))


@router.patch("/{fact_id}", response_model=ClientFactDetail)
async def change_client_fact(fact_id: uuid.UUID, body: ClientFactChange, session: DbSession, actor: CurrentActor) -> ClientFactDetail:
    """Change a fact. Every change is logged with what it was and what it became. Changing what an approved fact says sends it back to draft for a new approval."""
    service.require_marketing(actor)
    fact = await service.get(session, fact_id)
    service.need_open(fact)
    sent = body.model_dump(exclude_unset=True)
    old = {f: getattr(fact, f) for f in service.FIELDS}
    new = {f: (service.tidy(sent[f]) if isinstance(sent.get(f), str) else sent[f]) if f in sent else old[f] for f in service.FIELDS}
    if new["kind"] is None or new["claim"] is None:
        new["kind"], new["claim"] = new["kind"] or old["kind"], new["claim"] or old["claim"]
    await service.need_user(session, new["approver_id"])
    changed = service.describe(old, new)
    if changed:
        reopen = fact.status == "approved" and any(old[f] != new[f] for f in service.CONTENT)
        for f, v in new.items():
            setattr(fact, f, v)
        service.log(session, fact, actor, "changed", changed)
        if reopen:
            fact.status, fact.approved_by_id, fact.approved_at = "draft", None, None
            service.log(session, fact, actor, "reopened", "What it says changed, so it needs a new approval.")
        await session.commit()
    return await service.detail(session, fact)


@router.post("/{fact_id}/approve", response_model=ClientFactDetail)
async def approve_client_fact(fact_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ClientFactDetail:
    """Approve a draft fact: the named approver (or, when none is named, anyone but its author) or an admin. It needs its figure and its source."""
    service.require_marketing(actor)
    fact = await service.get(session, fact_id)
    service.check_approvable(fact, actor)
    fact.status, fact.approved_by_id, fact.approved_at = "approved", actor.user_id, utc_now_naive()
    service.log(session, fact, actor, "approved", None)
    await session.commit()
    return await service.detail(session, fact)


@router.post("/{fact_id}/retire", response_model=ClientFactDetail)
async def retire_client_fact(fact_id: uuid.UUID, body: Retire, session: DbSession, actor: CurrentActor) -> ClientFactDetail:
    """Take a fact out of use for good (nothing is deleted). A new fact replaces it."""
    service.require_marketing(actor)
    fact = await service.get(session, fact_id)
    service.need_open(fact)
    fact.status = "retired"
    service.log(session, fact, actor, "retired", service.tidy(body.reason))
    await session.commit()
    return await service.detail(session, fact)
