"""Reading and changing the plan: the version in force on a day, its history, and who it measures."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan.models import PlanPersonRecord, PlanVersionRecord
from gtm.modules.plan.schemas import PlanPerson, PlanPersonUpdate, PlanSettings, PlanVersion
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef


def can_edit(actor: Actor) -> bool:
    """Admins and whoever can manage the team (the Head of Sales) set the plan's numbers."""
    return actor.can("manage_plan")


def require_edit(actor: Actor) -> None:
    if not can_edit(actor) or actor.impersonated_by:
        raise Forbidden("Only admins and the Head of Sales change the sales plan.")


async def in_force(session: AsyncSession, day: date) -> tuple[PlanVersionRecord | None, PlanSettings]:
    """The version that applies on ``day``: the latest one effective by then, else the earliest, else the defaults."""
    row = await session.scalar(select(PlanVersionRecord).where(PlanVersionRecord.effective_from <= day).order_by(PlanVersionRecord.effective_from.desc()).limit(1))
    if row is None:
        row = await session.scalar(select(PlanVersionRecord).order_by(PlanVersionRecord.effective_from).limit(1))
    return row, PlanSettings.model_validate(row.settings if row else {})


async def first_effective(session: AsyncSession) -> date | None:
    return await session.scalar(select(PlanVersionRecord.effective_from).order_by(PlanVersionRecord.effective_from).limit(1))


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.email).where(UserRecord.id.in_(wanted)))
    return {r.id: r.name or r.email for r in rows}


async def versions(session: AsyncSession) -> list[PlanVersion]:
    rows = (await session.scalars(select(PlanVersionRecord).order_by(PlanVersionRecord.effective_from.desc()))).all()
    names = await _names(session, {r.created_by_id for r in rows})
    return [PlanVersion(id=r.id, effective_from=r.effective_from, note=r.note, created_at=r.created_at,
                        created_by=PersonRef(id=r.created_by_id, name=names[r.created_by_id]) if r.created_by_id in names else None)
            for r in rows]  # fmt: skip


async def save(session: AsyncSession, actor: Actor, settings: PlanSettings, effective_from: date, note: str | None) -> PlanVersionRecord:
    """A new version from ``effective_from``; saving again for the same day replaces that day's version."""
    require_edit(actor)
    row = await session.scalar(select(PlanVersionRecord).where(PlanVersionRecord.effective_from == effective_from))
    if row is None:
        row = PlanVersionRecord(id=uuid.uuid4(), effective_from=effective_from)
    row.settings = settings.model_dump(mode="json")
    row.note = (note or "").strip() or None
    row.created_by_id = actor.user_id
    row.created_at = datetime.now(UTC)
    session.add(row)
    await session.commit()
    return row


async def people(session: AsyncSession) -> list[PlanPerson]:
    """Every active teammate, with how the plan measures them."""
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    plan = {p.user_id: p for p in (await session.scalars(select(PlanPersonRecord))).all()}
    out = []
    for u in users:
        p = plan.get(u.id)
        on_plan = p is not None and p.active
        out.append(PlanPerson(user=PersonRef(id=u.id, name=u.name or u.email), role=u.role, plan_role=p.plan_role if on_plan else None,  # type: ignore[arg-type]
                              starts_on=p.starts_on if p else None, active=on_plan))  # fmt: skip
    return out


async def measured(session: AsyncSession) -> dict[uuid.UUID, PlanPersonRecord]:
    rows = (await session.scalars(select(PlanPersonRecord).where(PlanPersonRecord.active.is_(True)))).all()
    return {r.user_id: r for r in rows}


async def save_people(session: AsyncSession, actor: Actor, changes: list[PlanPersonUpdate]) -> None:
    require_edit(actor)
    known = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_([c.user_id for c in changes])))).all())
    if missing := [c.user_id for c in changes if c.user_id not in known]:
        raise Unprocessable(f"Unknown teammate: {missing[0]}")
    now = datetime.now(UTC)
    for change in changes:
        row = await session.get(PlanPersonRecord, change.user_id)
        if change.plan_role is None:
            if row is not None:
                row.active, row.updated_by_id, row.updated_at = False, actor.user_id, now
            continue
        if row is None:
            row = PlanPersonRecord(user_id=change.user_id, plan_role=change.plan_role)
            session.add(row)
        row.plan_role, row.starts_on, row.active = change.plan_role, change.starts_on, True
        row.updated_by_id, row.updated_at = actor.user_id, now
    await session.commit()
