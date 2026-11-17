"""The reference program (Marketing): the pool of customers who may be a reference, requests for one, the account owner's approval, and 'call given'. Nothing is sent from here.

The Marketing team does everything except the owner's answer: the reference customer's account owner (a Sales AE, who may not be on the Marketing team) sees and answers only the requests addressed to them.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.advocacy import permissions, reference as service
from gtm.modules.advocacy.reference_models import ReferencePoolRecord as Pool
from gtm.modules.advocacy.reference_models import ReferenceRequestRecord as Request
from gtm.modules.advocacy.reference_schemas import (
    CallGivenBody, ChooseBody, DecisionBody, PoolChange, PoolCreate, PoolEntry, PoolStatus, ReferenceRequest, ReferenceRequestDetail, RequestCreate, RequestStatus, ReferenceTally,
)  # fmt: skip
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/advocacy/reference", tags=["advocacy"])


def _see(actor: Actor, request: Request) -> None:
    if not (actor.can("marketing_workspace") or actor.user_id == request.owner_id):
        raise Forbidden("Reference requests are for the Marketing team, and the account owner they're addressed to.")


@router.get("/tally", response_model=ReferenceTally)
async def get_reference_tally(session: DbSession, actor: CurrentActor) -> ReferenceTally:
    """Customers in the pool, how many are usable today, requests still open, and calls given: what the program's tiles read."""
    permissions.require_marketing(actor)
    return await service.tally(session)


@router.get("/pool", response_model=list[PoolEntry])
async def list_reference_pool(session: DbSession, actor: CurrentActor, status: PoolStatus | None = None) -> list[PoolEntry]:
    permissions.require_marketing(actor)
    query = select(Pool).order_by(Pool.updated_at.desc(), Pool.id).limit(500)
    if status:
        query = query.where(Pool.status == status)
    return await service.pool_items(session, list((await session.scalars(query)).all()))


@router.post("/pool", response_model=PoolEntry, status_code=201)
async def add_to_reference_pool(body: PoolCreate, session: DbSession, actor: CurrentActor) -> PoolEntry:
    """Put a customer in the pool. They are only offered for a request while a granted, unexpired 'reference' permission is on record."""
    permissions.require_marketing(actor)
    await permissions.need_customer(session, body.account_id)
    if await session.scalar(select(Pool.id).where(Pool.account_id == body.account_id)):
        raise Conflict("That customer is already in the pool.")
    now = utc_now_naive()
    entry = Pool(id=uuid.uuid4(), account_id=body.account_id, contact_name=permissions.tidy(body.contact_name), contact_title=permissions.tidy(body.contact_title), contact_email=service.tidy_email(body.contact_email),
                 industry=permissions.tidy(body.industry), region=permissions.tidy(body.region), use_cases=service.tidy_tags(body.use_cases), notes=permissions.tidy(body.notes), created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(entry)
    await session.commit()
    return (await service.pool_items(session, [entry]))[0]


@router.patch("/pool/{pool_id}", response_model=PoolEntry)
async def change_reference_pool_entry(pool_id: uuid.UUID, body: PoolChange, session: DbSession, actor: CurrentActor) -> PoolEntry:
    permissions.require_marketing(actor)
    entry = await service.get_entry(session, pool_id)
    sent = body.model_dump(exclude_unset=True)
    for field in ("contact_name", "contact_title", "industry", "region", "notes"):
        if field in sent:
            setattr(entry, field, permissions.tidy(sent[field]))
    if "contact_email" in sent:
        entry.contact_email = service.tidy_email(sent["contact_email"])
    if sent.get("use_cases") is not None:
        entry.use_cases = service.tidy_tags(sent["use_cases"])
    if sent.get("status"):
        entry.status = sent["status"]
    entry.updated_at = utc_now_naive()
    await session.commit()
    return (await service.pool_items(session, [entry]))[0]


@router.get("/requests", response_model=list[ReferenceRequest])
async def list_reference_requests(session: DbSession, actor: CurrentActor, status: RequestStatus | None = None, mine: bool = False, waiting_on_me: bool = False, addressed_to_me: bool = False) -> list[ReferenceRequest]:
    """Requests, newest first. 'waiting_on_me' (the ones waiting for your answer) and 'addressed_to_me' (every one addressed to you, answered or not: the Reference requests page) are the account owner's lists and need no Marketing access: only requests addressed to you."""
    if not (waiting_on_me or addressed_to_me):
        permissions.require_marketing(actor)
    query = select(Request).order_by(Request.created_at.desc()).limit(500)
    if waiting_on_me:
        query = query.where(Request.owner_id == actor.user_id, Request.status == "waiting_owner")
    if addressed_to_me:
        query = query.where(Request.owner_id == actor.user_id)
    if status:
        query = query.where(Request.status == status)
    if mine:
        query = query.where(Request.requested_by_id == actor.user_id)
    return await service.request_items(session, actor, list((await session.scalars(query)).all()))


@router.post("/requests", response_model=ReferenceRequestDetail, status_code=201)
async def request_a_reference(body: RequestCreate, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    """Ask for a reference for a prospect. The Advocacy Agent proposes candidates when it is on, otherwise they are ranked here. Nobody is contacted."""
    permissions.require_marketing(actor)
    request = await service.start(session, actor, need=body.need, for_account_id=body.for_account_id, industry=body.industry, region=body.region, use_case=body.use_case)
    await session.commit()
    return await service.detail(session, actor, request)


@router.get("/requests/{request_id}", response_model=ReferenceRequestDetail)
async def get_reference_request(request_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    request = await service.get(session, request_id)
    _see(actor, request)
    return await service.detail(session, actor, request)


@router.post("/requests/{request_id}/choose", response_model=ReferenceRequestDetail)
async def choose_a_reference(request_id: uuid.UUID, body: ChooseBody, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    """Pick one candidate. It goes to that customer's account owner for approval (they get a bell); 409 if the customer isn't usable or was asked inside the cool-down."""
    permissions.require_marketing(actor)
    request = await service.choose(session, actor, await service.get(session, request_id), body.pool_id)
    await session.commit()
    return await service.detail(session, actor, request)


@router.post("/requests/{request_id}/approve", response_model=ReferenceRequestDetail)
async def approve_a_reference(request_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    """The reference customer's account owner (or an admin) says yes. The use is logged and counted, and an ask is logged for the cool-down."""
    request = await service.get(session, request_id)
    _see(actor, request)
    await service.approve(session, actor, request)
    await session.commit()
    return await service.detail(session, actor, request)


@router.post("/requests/{request_id}/decline", response_model=ReferenceRequestDetail)
async def decline_a_reference(request_id: uuid.UUID, body: DecisionBody, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    request = await service.get(session, request_id)
    _see(actor, request)
    await service.decline(session, actor, request, body.note)
    await session.commit()
    return await service.detail(session, actor, request)


@router.post("/requests/{request_id}/cancel", response_model=ReferenceRequestDetail)
async def cancel_a_reference_request(request_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    permissions.require_marketing(actor)
    request = await service.cancel(session, actor, await service.get(session, request_id))
    await session.commit()
    return await service.detail(session, actor, request)


@router.post("/requests/{request_id}/call-given", response_model=ReferenceRequestDetail)
async def mark_reference_call_given(request_id: uuid.UUID, body: CallGivenBody, session: DbSession, actor: CurrentActor) -> ReferenceRequestDetail:
    """Mark by hand that the reference call happened (it is also marked automatically from a synced meeting with the reference contact)."""
    request = await service.get(session, request_id)
    _see(actor, request)
    await service.mark_by_hand(session, actor, request, on=body.on, meeting_id=body.meeting_id)
    await session.commit()
    return await service.detail(session, actor, request)
