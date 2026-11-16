"""Client permissions (Marketing): what each customer has agreed to let us use, with its sign-off and change log. Nothing is sent from here."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.advocacy import permissions as service
from gtm.modules.advocacy.models import ClientPermissionRecord as Record
from gtm.modules.advocacy.schemas import (
    CustomerRef, AdvocacySettings, AdvocacySettingsChange, ClientPermission, ClientPermissionChange, ClientPermissionCreate, ClientPermissionDetail, Kind, Signoff, Status,
)  # fmt: skip
from gtm.modules.marketing.tables import companies
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/client-permissions", tags=["advocacy"])
settings_router = APIRouter(prefix="/advocacy", tags=["advocacy"])  # the rules an admin sets for advocacy work


@router.get("", response_model=list[ClientPermission])
async def list_client_permissions(session: DbSession, actor: CurrentActor, account_id: uuid.UUID | None = None, kind: Kind | None = None, status: Status | None = None) -> list[ClientPermission]:
    """Every recorded permission, newest change first. A 'granted' one past its end date reads 'expired'."""
    service.require_marketing(actor)
    query = select(Record).order_by(Record.updated_at.desc(), Record.id).limit(500)
    if account_id:
        query = query.where(Record.account_id == account_id)
    if kind:
        query = query.where(Record.kind == kind)
    if status:
        query = query.where(Record.status == status)
    return await service.items(session, list((await session.scalars(query)).all()))


@router.get("/customers", response_model=list[CustomerRef])
async def list_customer_accounts(session: DbSession, actor: CurrentActor, q: Annotated[str, Query(max_length=100)] = "") -> list[CustomerRef]:
    """Customer accounts (a live Closed Won deal) to record a permission against, by name."""
    service.require_marketing(actor)
    query = select(companies.c.id, companies.c.name).where(companies.c.deleted_at.is_(None)).order_by(companies.c.name).limit(300)
    if q.strip():
        query = query.where(companies.c.name.ilike(f"%{q.strip()}%"))
    rows = (await session.execute(query)).all()
    mine = await service.customers_of(session, {r.id for r in rows})
    return [CustomerRef(id=r.id, name=r.name) for r in rows if r.id in mine][:50]


@router.get("/signoff", response_model=Signoff)
async def get_client_signoff(account_id: uuid.UUID, session: DbSession, actor: CurrentActor, kind: Kind = "case_study") -> Signoff:
    """Is this customer's sign-off for that use on record today? (Case-study approval asks this.)"""
    service.require_marketing(actor)
    return await service.signoff(session, account_id, kind)


@router.post("", response_model=ClientPermissionDetail, status_code=201)
async def create_client_permission(body: ClientPermissionCreate, session: DbSession, actor: CurrentActor) -> ClientPermissionDetail:
    service.require_marketing(actor)
    await service.need_customer(session, body.account_id)
    values = service.checked({f: (service.tidy(getattr(body, f)) if isinstance(getattr(body, f), str) and f != "status" else getattr(body, f)) for f in service.FIELDS})
    now = utc_now_naive()
    permission = Record(id=uuid.uuid4(), account_id=body.account_id, kind=body.kind, created_by_id=actor.user_id, created_at=now, updated_at=now, **values)
    session.add(permission)
    await session.flush()
    service.log(session, permission, actor, "created", f"{body.kind.replace('_', ' ')}: {values['status']}")
    await session.commit()
    return await service.detail(session, permission)


@router.get("/{permission_id}", response_model=ClientPermissionDetail)
async def get_client_permission(permission_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ClientPermissionDetail:
    service.require_marketing(actor)
    return await service.detail(session, await service.get(session, permission_id))


@router.patch("/{permission_id}", response_model=ClientPermissionDetail)
async def change_client_permission(permission_id: uuid.UUID, body: ClientPermissionChange, session: DbSession, actor: CurrentActor) -> ClientPermissionDetail:
    """Change a permission (a status, a date, the sign-off). Every change is logged with what it was and what it became; nothing is deleted, withdraw it instead."""
    service.require_marketing(actor)
    permission = await service.get(session, permission_id)
    old = {f: getattr(permission, f) for f in service.FIELDS}
    sent = body.model_dump(exclude_unset=True)
    new = {f: (service.tidy(sent[f]) if isinstance(sent.get(f), str) and f != "status" else sent[f]) if f in sent else old[f] for f in service.FIELDS}
    if new["status"] is None:
        new["status"] = old["status"]
    service.checked(new)
    changed = service.describe(old, new)
    if changed:
        for f, v in new.items():
            setattr(permission, f, v)
        service.log(session, permission, actor, "changed", changed)
        await session.commit()
    return await service.detail(session, permission)


@settings_router.get("/settings", response_model=AdvocacySettings)
async def get_advocacy_settings(session: DbSession, actor: CurrentActor) -> AdvocacySettings:
    service.require_marketing(actor)
    row = await service.settings(session)
    return AdvocacySettings(case_study_needs_signoff=row.case_study_needs_signoff, ask_cooldown_days=row.ask_cooldown_days)


@settings_router.put("/settings", response_model=AdvocacySettings)
async def change_advocacy_settings(body: AdvocacySettingsChange, session: DbSession, actor: CurrentActor) -> AdvocacySettings:
    """An admin sets the two advocacy rules: whether a case study needs a sign-off, and the days between asks to one customer."""
    service.require_admin(actor)
    row = await service.settings(session)
    if body.case_study_needs_signoff is not None:
        row.case_study_needs_signoff = body.case_study_needs_signoff
    if body.ask_cooldown_days is not None:
        row.ask_cooldown_days = body.ask_cooldown_days
    row.updated_by_id, row.updated_at = actor.user_id, utc_now_naive()
    await session.commit()
    return AdvocacySettings(case_study_needs_signoff=row.case_study_needs_signoff, ask_cooldown_days=row.ask_cooldown_days)
