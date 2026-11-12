"""Quotas as a table an admin edits: one row per kind, period and (optionally) person.

For a person and a period the answer is, in order: their own row, the ramp rules when their start date puts them in ramp,
the role's row for that period, then the plan settings' default. Everything that shows a quota reads it through here.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan.models import PlanQuotaRecord
from gtm.modules.plan.schemas import PlanQuota, PlanQuotaIn
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

AE_CLOSURE, SDR_POINTS = "ae_closure", "sdr_points"


@dataclass(frozen=True)
class Quotas:
    """Every quota row, read once per request."""

    everyone: dict[tuple[str, date], float] = field(default_factory=dict)
    people: dict[tuple[str, date, uuid.UUID], float] = field(default_factory=dict)

    def person(self, kind: str, start: date, user_id: uuid.UUID | None) -> float | None:
        return self.people.get((kind, start, user_id)) if user_id else None

    def role(self, kind: str, start: date) -> float | None:
        return self.everyone.get((kind, start))


async def load(session: AsyncSession) -> Quotas:
    rows = (await session.scalars(select(PlanQuotaRecord))).all()
    everyone = {(r.kind, r.period_start): float(r.amount) for r in rows if r.user_id is None}
    people = {(r.kind, r.period_start, r.user_id): float(r.amount) for r in rows if r.user_id is not None}
    return Quotas(everyone, people)


async def listing(session: AsyncSession) -> list[PlanQuota]:
    rows = (await session.scalars(select(PlanQuotaRecord).order_by(PlanQuotaRecord.kind, PlanQuotaRecord.period_start.desc()))).all()
    names = {u.id: u.name or u.email for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({r.user_id for r in rows if r.user_id})))).all()} if rows else {}
    return [PlanQuota(id=r.id, kind=r.kind, period_start=r.period_start, amount=float(r.amount), note=r.note,  # type: ignore[arg-type]
                      person=PersonRef(id=r.user_id, name=names.get(r.user_id, "Teammate")) if r.user_id else None) for r in rows]  # fmt: skip


async def save(session: AsyncSession, actor: Actor, body: PlanQuotaIn) -> None:
    """Set one quota (replacing the same kind, period and person), or clear it with an empty amount."""
    if body.period_start.day != 1 or (body.kind == AE_CLOSURE and body.period_start.month not in (1, 4, 7, 10)):
        raise Unprocessable("A quota's period starts on the first day of a month, and an AE's on the first day of a quarter.")
    await bind_actor(session, actor.user_id)
    row = await session.scalar(select(PlanQuotaRecord).where(
        PlanQuotaRecord.kind == body.kind, PlanQuotaRecord.period_start == body.period_start,
        PlanQuotaRecord.user_id == body.user_id if body.user_id else PlanQuotaRecord.user_id.is_(None)))  # fmt: skip
    if body.amount is None:
        if row is not None:
            await session.execute(delete(PlanQuotaRecord).where(PlanQuotaRecord.id == row.id))
    else:
        if row is None:
            row = PlanQuotaRecord(id=uuid.uuid4(), kind=body.kind, period_start=body.period_start, user_id=body.user_id)
            session.add(row)
        row.amount, row.note = body.amount, (body.note or "").strip() or None
        row.updated_by_id, row.updated_at = actor.user_id, datetime.now(UTC)
    await session.commit()
