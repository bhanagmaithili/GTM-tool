"""How many Studio workflows run at once, and when to ease off. Studio allows 15, so 2 stay free for what people start by hand and for agent calls."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

WORKFLOWS_AT_ONCE = 13
EASE_OFF_WINDOW = timedelta(minutes=15)
EASE_OFF_SHARE = 0.10
# Fewer than this and one failure is already over the share, which says nothing.
EASE_OFF_SAMPLE = 10
FAILED_IN_A_ROW = 3
_FAILED = ("failed", "failed_to_start", "no_result")
_LOOK_AGAIN = timedelta(seconds=15)
_PACIFIC = ZoneInfo("America/Los_Angeles")
# The daily deal watch starts about 150 runs at 06:00 PT, and they need the room.
_DEAL_WATCH_FROM, _DEAL_WATCH_TO = time(5, 30), time(7, 0)


def _workflows() -> object:
    return select(StudioJobSlotRecord.key).where(StudioJobSlotRecord.kind == "workflow")


def in_deal_watch_window(now: datetime) -> bool:
    """Times here are UTC with no zone on them."""
    local = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(_PACIFIC).time()
    return _DEAL_WATCH_FROM <= local < _DEAL_WATCH_TO


async def backing_off(session: AsyncSession, now: datetime) -> str | None:
    """Why to run at half speed, if so. It reads the last 15 minutes, so it lifts by itself once the failures are that old."""
    ended = (await session.scalars(
        select(StudioRunRecord.status).where(StudioRunRecord.job_slot.in_(_workflows()), StudioRunRecord.is_test.is_(False), StudioRunRecord.ended_at >= now - EASE_OFF_WINDOW)
        .order_by(StudioRunRecord.ended_at.desc())
    )).all()  # fmt: skip
    latest = ended[:FAILED_IN_A_ROW]
    if len(latest) == FAILED_IN_A_ROW and all(status in _FAILED for status in latest):
        return f"Running at half speed: the last {FAILED_IN_A_ROW} Studio runs failed."
    failed = sum(1 for status in ended if status in _FAILED)
    if len(ended) >= EASE_OFF_SAMPLE and failed / len(ended) > EASE_OFF_SHARE:
        return f"Running at half speed: {failed} of {len(ended)} Studio runs failed in the last 15 minutes."
    return None


async def hold_over_limit(session: AsyncSession, now: datetime) -> int:
    """Queued workflows beyond the limit look again shortly, oldest first. Agent calls don't count, and a held run hasn't started, so its clock isn't running."""
    limit = WORKFLOWS_AT_ONCE // 2 if await backing_off(session, now) else WORKFLOWS_AT_ONCE
    running = await session.scalar(select(func.count()).select_from(StudioRunRecord).where(StudioRunRecord.status == "running", StudioRunRecord.job_slot.in_(_workflows()))) or 0
    over = (await session.scalars(
        select(StudioRunRecord.id).where(StudioRunRecord.status == "queued", StudioRunRecord.job_slot.in_(_workflows()), or_(StudioRunRecord.next_attempt_at.is_(None), StudioRunRecord.next_attempt_at <= now), StudioRunRecord.queued_at <= now)
        .order_by(StudioRunRecord.queued_at).offset(max(0, limit - running))
    )).all()  # fmt: skip
    if over:
        await session.execute(update(StudioRunRecord).where(StudioRunRecord.id.in_(over)).values(next_attempt_at=now + _LOOK_AGAIN))
    await session.commit()
    return len(over)
