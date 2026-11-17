"""Expansion (Marketing): milestones on customer accounts, and the play card a go-live raises. Nothing is sent from here and no deal or account is changed."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.expansion import handoff, service
from gtm.modules.expansion.models import ExpansionMilestoneRecord as MilestoneRecord
from gtm.modules.expansion.models import ExpansionPlayRecord as PlayRecord
from gtm.modules.expansion.schemas import (
    ExpansionCustomer as CustomerRef, ExpansionMilestone as Milestone, ExpansionMilestoneChange as MilestoneChange, ExpansionMilestoneCreate as MilestoneCreate,
    ExpansionPlay as Play, ExpansionPlayDetail as PlayDetail, ExpansionSettings, ExpansionSettingsChange, ExpansionSyncResult as SyncResult, Kind, PlayDecision as Decision, PlayStatus,
)  # fmt: skip
from gtm.modules.marketing.tables import companies
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/expansion", tags=["expansion"])


@router.get("/customers", response_model=list[CustomerRef])
async def list_expansion_customers(session: DbSession, actor: CurrentActor, q: Annotated[str, Query(max_length=100)] = "") -> list[CustomerRef]:
    """Customer accounts (a live Closed Won deal) a milestone can be recorded against, by name."""
    service.require_marketing(actor)
    query = select(companies.c.id, companies.c.name).where(companies.c.deleted_at.is_(None)).order_by(companies.c.name).limit(300)
    if q.strip():
        query = query.where(companies.c.name.ilike(f"%{q.strip()}%"))
    rows = (await session.execute(query)).all()
    mine = await service.customers_of(session, {r.id for r in rows})
    return [CustomerRef(id=r.id, name=r.name) for r in rows if r.id in mine][:50]


@router.get("/milestones", response_model=list[Milestone])
async def list_expansion_milestones(session: DbSession, actor: CurrentActor, account_id: uuid.UUID | None = None, kind: Kind | None = None) -> list[Milestone]:
    service.require_marketing(actor)
    query = select(MilestoneRecord).order_by(MilestoneRecord.created_at.desc(), MilestoneRecord.id).limit(500)
    if account_id:
        query = query.where(MilestoneRecord.account_id == account_id)
    if kind:
        query = query.where(MilestoneRecord.kind == kind)
    return await service.milestones(session, list((await session.scalars(query)).all()))


@router.post("/milestones", response_model=Milestone, status_code=201)
async def create_expansion_milestone(body: MilestoneCreate, session: DbSession, actor: CurrentActor) -> Milestone:
    """Record a go-live, a milestone or a renewal on a customer. A go-live also raises a play card and a Marketing task."""
    service.require_marketing(actor)
    await service.need_customer(session, body.account_id)
    if body.kind == "renewal" and body.due_on is None:
        raise Unprocessable("A renewal needs its date.")
    now = utc_now_naive()
    milestone = MilestoneRecord(
        id=uuid.uuid4(), account_id=body.account_id, kind=body.kind, title=body.title.strip(), happened_on=body.happened_on or (service.today() if body.kind == "go_live" else None),
        due_on=body.due_on, notes=service.tidy(body.notes), source="manual", created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    if not milestone.title:
        raise Unprocessable("A milestone needs a title.")
    session.add(milestone)
    await session.flush()
    service.log(session, "milestone", milestone.id, actor, "created", f"{body.kind.replace('_', ' ')}: {milestone.title}")
    await service.raise_play(session, milestone, actor)
    await session.commit()
    return (await service.milestones(session, [milestone]))[0]


@router.patch("/milestones/{milestone_id}", response_model=Milestone)
async def change_expansion_milestone(milestone_id: uuid.UUID, body: MilestoneChange, session: DbSession, actor: CurrentActor) -> Milestone:
    """Change a milestone's title, dates or notes; every change is logged with what it was and what it became. Nothing is deleted."""
    service.require_marketing(actor)
    milestone = await service.get_milestone(session, milestone_id)
    old = {f: getattr(milestone, f) for f in service.FIELDS}
    sent = body.model_dump(exclude_unset=True)
    new = {f: (service.tidy(sent[f]) if isinstance(sent.get(f), str) else sent[f]) if f in sent else old[f] for f in service.FIELDS}
    if not new["title"]:
        raise Unprocessable("A milestone needs a title.")
    if milestone.kind == "renewal" and new["due_on"] is None:
        raise Unprocessable("A renewal needs its date.")
    changed = service.describe(old, new)
    if changed:
        for f, v in new.items():
            setattr(milestone, f, v)
        milestone.updated_at = utc_now_naive()
        service.log(session, "milestone", milestone.id, actor, "changed", changed)
        await session.commit()
    return (await service.milestones(session, [milestone]))[0]


@router.get("/plays", response_model=list[Play])
async def list_expansion_plays(session: DbSession, actor: CurrentActor, status: PlayStatus | None = None) -> list[Play]:
    """The expansion play cards, newest first."""
    service.require_marketing(actor)
    query = select(PlayRecord).order_by(PlayRecord.created_at.desc(), PlayRecord.id).limit(500)
    if status:
        query = query.where(PlayRecord.status == status)
    return await service.plays(session, list((await session.scalars(query)).all()))


@router.get("/plays/{play_id}", response_model=PlayDetail)
async def get_expansion_play(play_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PlayDetail:
    service.require_marketing(actor)
    return await service.detail(session, await service.get_play(session, play_id))


@router.post("/plays/{play_id}/accept", response_model=PlayDetail)
async def accept_expansion_play(play_id: uuid.UUID, body: Decision, session: DbSession, actor: CurrentActor) -> PlayDetail:
    """Accept a play card: it is final and closes its task. It hands the customer to its AE: an expansion deal, and a draft email on their Review & send. Nothing is sent."""
    service.require_marketing(actor)
    play = await service.get_play(session, play_id)
    await service.decide(session, play, actor, "accepted", service.tidy(body.note))
    try:
        await handoff.open_expansion(session, play, actor)
    except Exception:
        await session.rollback()  # a refused hand-over leaves the card open: the accept is not kept
        raise
    await session.commit()
    return await service.detail(session, play)


@router.post("/plays/{play_id}/decline", response_model=PlayDetail)
async def decline_expansion_play(play_id: uuid.UUID, body: Decision, session: DbSession, actor: CurrentActor) -> PlayDetail:
    """Decline a play card, with the reason: final, and closes its task."""
    service.require_marketing(actor)
    play = await service.get_play(session, play_id)
    await service.decide(session, play, actor, "declined", service.tidy(body.note))
    await session.commit()
    return await service.detail(session, play)


@router.post("/sync", response_model=SyncResult)
async def sync_expansion_customers(session: DbSession, actor: CurrentActor) -> SyncResult:
    """Look at the Closed Won deals now (read-only) and add a go-live milestone and play card for any customer that has none yet."""
    service.require_marketing(actor)
    seen, added, plays = await service.sync(session, actor)
    await session.commit()
    return SyncResult(customers_seen=seen, milestones_added=added, plays_added=plays)


@router.get("/settings", response_model=ExpansionSettings)
async def get_expansion_settings(session: DbSession, actor: CurrentActor) -> ExpansionSettings:
    service.require_marketing(actor)
    row = await service.settings(session)
    return ExpansionSettings(auto_sync=row.auto_sync, daily_check=row.daily_check)


@router.put("/settings", response_model=ExpansionSettings)
async def change_expansion_settings(body: ExpansionSettingsChange, session: DbSession, actor: CurrentActor) -> ExpansionSettings:
    """An admin turns the daily Closed Won sweep, and the daily check for anniversaries and coming renewals, on or off (both off until turned on)."""
    service.require_admin(actor)
    row = await service.settings(session)
    if body.auto_sync is not None:
        row.auto_sync = body.auto_sync
    if body.daily_check is not None:
        row.daily_check = body.daily_check
    row.updated_by_id, row.updated_at = actor.user_id, utc_now_naive()
    await session.commit()
    return ExpansionSettings(auto_sync=row.auto_sync, daily_check=row.daily_check)
