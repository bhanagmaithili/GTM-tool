"""Small things everything in the deal cycle needs."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.models import DealCycleSettingsRecord, DealStateRecord
from gtm.modules.dealcycle.vocabulary import ACTIVE_RUN_STATES, DEFAULT_LADDER, RAKESH_EMAIL, WHOLE_SLOTS, slot_for
from gtm.modules.deals.models import DealRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord


async def state_of(session: AsyncSession, deal_id: uuid.UUID) -> DealStateRecord:
    row = await session.get(DealStateRecord, deal_id)
    if row is None:
        await session.execute(insert(DealStateRecord).values(deal_id=deal_id).on_conflict_do_nothing())
        row = await session.get(DealStateRecord, deal_id)
    return row


async def settings_of(session: AsyncSession) -> DealCycleSettingsRecord:
    row = await session.get(DealCycleSettingsRecord, 1)
    if row is None:
        row = DealCycleSettingsRecord(id=1, ladder=list(DEFAULT_LADDER), rakesh_email=RAKESH_EMAIL, pricing_approvers=[RAKESH_EMAIL])
        session.add(row)
        await session.flush()
    return row


def approvers_in_order(settings: DealCycleSettingsRecord) -> list[str]:
    return [value.lower() for value in settings.pricing_approvers or []]


def next_business_day(day: date) -> date:
    following = day + timedelta(days=1)
    while following.weekday() >= 5:
        following += timedelta(days=1)
    return following


def add_business_days(start: datetime, days: int) -> datetime:
    moved = start
    for _ in range(days):
        moved = moved + timedelta(days=1)
        while moved.weekday() >= 5:
            moved += timedelta(days=1)
    return moved


def business_days_between(start: datetime, end: datetime) -> int:
    """Whole business days from one moment to another, so 24 hours from Friday afternoon is Monday afternoon."""
    if end <= start:
        return 0
    count = 0
    moving = start
    while True:
        moving = add_business_days(moving, 1)
        if moving > end:
            return count
        count += 1


async def queue_run(session: AsyncSession, deal: DealRecord, event: str, now: datetime, *, meeting_id: uuid.UUID | None = None, started_by: uuid.UUID | None = None, extra: dict[str, Any] | None = None) -> StudioRunRecord | None:
    """One run per deal at a time. What arrives while one's going is picked up by the next reply or watch run. Without a slot, nothing starts."""
    slot = await session.get(StudioJobSlotRecord, slot_for(deal.workspace))
    if slot is None or not slot.ready:
        return None
    running = await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot.in_(WHOLE_SLOTS), StudioRunRecord.entity_id == deal.id, StudioRunRecord.status.in_(ACTIVE_RUN_STATES)).limit(1))
    queued = await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot.in_(WHOLE_SLOTS), StudioRunRecord.status == "queued", StudioRunRecord.request["deal_id"].astext == str(deal.id)).limit(1))
    if running or queued:
        return None
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[],
        request={"event": event, "deal_id": str(deal.id), **({"meeting_id": str(meeting_id)} if meeting_id else {}), **(extra or {})},
    )  # fmt: skip
    session.add(run)
    await session.flush()
    (await state_of(session, deal.id)).last_run_at = now
    return run
