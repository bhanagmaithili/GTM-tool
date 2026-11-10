"""A Studio job whose last runs all failed, told once per streak (health check, 10 Nov: sourcing, intent and partner research went quiet for days
with nobody told, because the stopped-run email skips research and a run's own email is one per run, lost in the rest).

A streak is the newest runs of one slot in a row that ended failed, failed to start or sent no result. At FAILED_IN_A_ROW the rules for a run problem hear about
it once, naming the slot, the count so far and the last error. A run that succeeds ends the streak, so the next one is a new alert. It only reads runs and
tells people: it starts, retries and changes nothing.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.notifications import events as notification_events
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.pacing import FAILED_IN_A_ROW

FAILED = ("failed", "failed_to_start", "no_result")
# A slot that hasn't ended a run in this long isn't going wrong now, it's idle.
RECENT = timedelta(days=7)
# How far back one streak is followed to tell it from the next.
LONGEST = 100

_r = StudioRunRecord


async def _recent_slots(session: AsyncSession, now: datetime) -> list[str]:
    return list((await session.scalars(select(_r.job_slot).where(_r.is_test.is_(False), _r.ended_at.is_not(None), _r.ended_at >= now - RECENT).distinct())).all())


async def _newest_ended(session: AsyncSession, slot: str, limit: int) -> list[Any]:
    return list((await session.execute(
        select(_r.id, _r.status, _r.error, _r.ended_at).where(_r.job_slot == slot, _r.is_test.is_(False), _r.ended_at.is_not(None)).order_by(_r.ended_at.desc(), _r.id).limit(limit)
    )).all())  # fmt: skip


def streak_of(runs: list[Any]) -> list[Any]:
    """The newest runs, newest first, up to the first that didn't fail."""
    found = []
    for run in runs:
        if run.status not in FAILED:
            break
        found.append(run)
    return found


async def check(session: AsyncSession, now: datetime) -> int:
    """Tell the run-problem rules about each slot that has just reached its streak. Once per streak: a second look finds it already told."""
    told = 0
    for slot in await _recent_slots(session, now):
        # The cheap look first: a slot that isn't failing three in a row is most of them, most of the time.
        if len(streak_of(await _newest_ended(session, slot, FAILED_IN_A_ROW))) < FAILED_IN_A_ROW:
            continue
        run = await _newest_ended(session, slot, LONGEST)
        streak = streak_of(run)
        key = f"slot-health:{slot}:{streak[-1].id}"
        if await session.scalar(select(NotificationSendRecord.id).where(NotificationSendRecord.dedupe_key == key).limit(1)) is not None:
            continue
        told += await notification_events.slot_unhealthy(session, slot, len(streak), streak[0].error, streak[0].id, key, now)
    return told
