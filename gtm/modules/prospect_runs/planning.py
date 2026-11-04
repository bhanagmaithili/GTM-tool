"""Which accounts get prospected: each one as it enters the backlog, and everything else at once, slowly, when an admin asks."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.customers import customers_among
from gtm.modules.prospect_runs import queueing, readiness
from gtm.modules.prospect_runs.vocabulary import BACKFILL_GAP, MIN_READY, PLAN_BATCH, SLOT
from gtm.modules.sourcing import backlog
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import UNASSIGNED_STATUSES
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord

_a = SourcingAccountRecord
BACKFILL_STATUSES = (*UNASSIGNED_STATUSES, "snoozed", "assigned")


async def plan_backlogged(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """New arrivals in the backlog. They wait here, not in Studio, until the slot is set up and this environment may run them."""
    slot = await queueing.usable_slot(session)
    if not allowed or slot is None:
        await session.commit()
        return 0
    rows = list((await session.scalars(
        select(_a).where(_a.status.in_(UNASSIGNED_STATUSES), _a.is_test.is_(False), _a.prospect_requested_at.is_(None), or_(_a.company_id.is_not(None), _a.reviewed_by_id.is_not(None)))
        .order_by(_a.backlog_at.asc().nulls_last(), _a.id).limit(PLAN_BATCH)
    )).all())  # fmt: skip
    if not rows:
        await session.commit()
        return 0
    await _ensure_companies(session, rows)
    queued = 0
    for row in rows:
        if row.company_id and await queueing.queue_run(session, slot, row.company_id, "new", now, section=row.section):
            queued += 1
        row.prospect_requested_at = now
    await session.commit()
    return queued


async def _ensure_companies(session: AsyncSession, rows: list[SourcingAccountRecord]) -> None:
    missing = [row for row in rows if not row.company_id]
    if not missing:
        return
    reviewer = next((row.reviewed_by_id for row in missing if row.reviewed_by_id), None)
    user = await session.get(UserRecord, reviewer) if reviewer else None
    actor = Actor(user_id=reviewer, email=user.email if user else "", name=user.name if user else "Account Research", role="system")  # type: ignore[arg-type]
    await apply_companies(session, actor, missing)


async def apply_companies(session: AsyncSession, actor: Actor, rows: list[SourcingAccountRecord]) -> None:
    companies = await backlog.ensure_companies(session, actor, rows, hidden=True)
    for row in rows:
        row.company_id = row.company_id or companies.get(row.domain.lower())


async def _backfill_rows(session: AsyncSession, sections: set[str]) -> list[SourcingAccountRecord]:
    rows = (await session.scalars(select(_a).where(_a.section.in_(sections), _a.is_test.is_(False), _a.status.in_(BACKFILL_STATUSES)).order_by(backlog.rank_expression().desc(), _a.id))).all()
    states = await readiness.for_companies(session, [row.company_id for row in rows])
    customers = await customers_among(session, [row.company_id for row in rows])
    seen: set[uuid.UUID] = set()
    wanted = []
    for row in rows:
        if row.company_id:
            if row.company_id in seen or row.company_id in customers or states[row.company_id].ready >= MIN_READY:
                continue
            seen.add(row.company_id)
        wanted.append(row)
    return wanted


async def backfill_count(session: AsyncSession, sections: set[str]) -> int:
    return len(await _backfill_rows(session, sections))


async def backfill(session: AsyncSession, actor: Actor, sections: set[str], now: datetime) -> int:
    """One account every three minutes, after anything a backfill already lined up. A worker that dies loses nothing, as each is a queued run."""
    slot = await queueing.usable_slot(session)
    if slot is None:
        return 0
    rows = await _backfill_rows(session, sections)
    await apply_companies(session, actor, [row for row in rows if not row.company_id])
    last = await session.scalar(select(func.max(StudioRunRecord.queued_at)).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.status == "queued"))
    due = max(now, last + BACKFILL_GAP) if last else now
    queued = 0
    for row in rows:
        row.prospect_requested_at = row.prospect_requested_at or now
        if row.company_id and await queueing.queue_run(session, slot, row.company_id, "new", now, section=row.section, started_by=actor.user_id, due=due):
            queued += 1
            due += BACKFILL_GAP
    await session.commit()
    return queued
