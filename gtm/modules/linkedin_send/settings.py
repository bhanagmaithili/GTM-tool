"""The kill switch, the limits and each rep's switch (spec 36.3 and 36.4). Kept apart from the queue, so the rule for a campaign's LinkedIn steps can ask without loading it."""
from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models import LinkedInSendRepRecord, LinkedInSendSettingsRecord
from gtm.modules.linkedin_send.vocabulary import DEFAULTS, HARD_MAX, MIN_DELAY_FLOOR, OFF
from gtm.modules.sequences import timing
from gtm.platform.errors import Unprocessable

_ONE = 1


async def row_of(session: AsyncSession) -> LinkedInSendSettingsRecord:
    await session.execute(insert(LinkedInSendSettingsRecord).values(id=_ONE, settings={}).on_conflict_do_nothing(index_elements=["id"]))
    return await session.get(LinkedInSendSettingsRecord, _ONE, populate_existing=True)  # type: ignore[return-value]


def limits_in(stored: dict[str, Any] | None) -> dict[str, Any]:
    """What's stored over the defaults, never past a hard maximum, whatever's been saved."""
    merged = {**DEFAULTS, **(stored or {})}
    for key, ceiling in HARD_MAX.items():
        merged[key] = min(int(merged[key]), ceiling)
    merged["min_delay_s"] = max(int(merged["min_delay_s"]), MIN_DELAY_FLOOR)
    merged["max_delay_s"] = max(int(merged["max_delay_s"]), merged["min_delay_s"])
    return merged


async def load(session: AsyncSession) -> dict[str, Any]:
    row = await session.get(LinkedInSendSettingsRecord, _ONE)
    return limits_in(row.settings if row else None)


def checked(change: dict[str, Any]) -> dict[str, Any]:
    for key, ceiling in HARD_MAX.items():
        if int(change[key]) > ceiling:
            raise Unprocessable(f"{key.replace('_', ' ').capitalize()} can't go above {ceiling}.")
    if int(change["min_delay_s"]) < MIN_DELAY_FLOOR:
        raise Unprocessable(f"The shortest pause can't be under {MIN_DELAY_FLOOR} seconds.")
    if int(change["min_delay_s"]) > int(change["max_delay_s"]):
        raise Unprocessable("The shortest pause can't be longer than the longest.")
    if timing.hhmm(change["hours_start"], time(8)) >= timing.hhmm(change["hours_end"], time(18)):
        raise Unprocessable("The working hours have to start before they end.")
    return change


async def rep_of(session: AsyncSession, user_id: uuid.UUID) -> LinkedInSendRepRecord:
    await session.execute(insert(LinkedInSendRepRecord).values(user_id=user_id).on_conflict_do_nothing(index_elements=["user_id"]))
    return await session.get(LinkedInSendRepRecord, user_id, populate_existing=True)  # type: ignore[return-value]


def is_on(limits: dict[str, Any], rep: LinkedInSendRepRecord | None) -> bool:
    return bool(limits["enabled"]) and rep is not None and rep.enabled and rep.mode != OFF


def has_watchtower(rep: LinkedInSendRepRecord | None) -> bool:
    """It has checked in from their browser at least once. Turned on without it, a rep's campaign steps would wait on nothing."""
    return rep is not None and rep.last_poll_at is not None


async def sending_on(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    """Whether this rep's LinkedIn steps go through Watchtower. Otherwise they stay manual tasks."""
    if user_id is None:
        return False
    rep = await session.get(LinkedInSendRepRecord, user_id)
    return is_on(await load(session), rep) and has_watchtower(rep)


def zone_of(rep: LinkedInSendRepRecord | None) -> Any:
    return timing.zone((rep.timezone_set or rep.timezone) if rep else None, "America/Los_Angeles")


def in_hours(limits: dict[str, Any], rep: LinkedInSendRepRecord | None, now: datetime) -> bool:
    """Weekdays, inside the working hours, in the zone they work in, unless they've chosen any time in Watchtower."""
    if rep is not None and rep.any_hours:
        return True
    local = now.replace(tzinfo=timing.UTC).astimezone(zone_of(rep))
    return local.weekday() < 5 and timing.hhmm(limits["hours_start"], time(8)) <= local.time() < timing.hhmm(limits["hours_end"], time(18))


def next_working_morning(rep: LinkedInSendRepRecord | None, limits: dict[str, Any], now: datetime) -> datetime:
    zone = zone_of(rep)
    day = now.replace(tzinfo=timing.UTC).astimezone(zone).date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return datetime.combine(day, timing.hhmm(limits["hours_start"], time(8)), tzinfo=zone).astimezone(timing.UTC).replace(tzinfo=None)


def working_days_since(rep: LinkedInSendRepRecord | None, since: datetime, now: datetime) -> int:
    """Whole working days between two moments, in the rep's own calendar."""
    zone = zone_of(rep)
    day = since.replace(tzinfo=timing.UTC).astimezone(zone).date()
    last = now.replace(tzinfo=timing.UTC).astimezone(zone).date()
    count = 0
    while day < last:
        day += timedelta(days=1)
        count += day.weekday() < 5
    return count


def week_start(rep: LinkedInSendRepRecord | None, now: datetime) -> datetime:
    """Monday's midnight where the rep is, as UTC naive."""
    zone = zone_of(rep)
    today = now.replace(tzinfo=timing.UTC).astimezone(zone).date()
    return datetime.combine(today - timedelta(days=today.weekday()), time(0), tzinfo=zone).astimezone(timing.UTC).replace(tzinfo=None)
