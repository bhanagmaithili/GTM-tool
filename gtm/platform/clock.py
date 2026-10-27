"""The person's own day: "today" and "this week" start at their local midnight, not UTC's."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from gtm.platform.types import utc_now_naive


def zone_for(tz: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(tz or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


@dataclass(frozen=True)
class LocalDay:
    """Bounds as naive UTC, to compare with the legacy timestamp columns."""

    date: date
    now: datetime
    start: datetime
    end: datetime
    week_end: datetime


def local_day(tz: str | None, now: datetime | None = None) -> LocalDay:
    zone = zone_for(tz)
    current = now or utc_now_naive()
    local = current.replace(tzinfo=timezone.utc).astimezone(zone)
    midnight = datetime.combine(local.date(), time.min, tzinfo=zone)
    # The week runs to the end of Sunday, as reps plan it.
    days_left = 7 - local.weekday()
    return LocalDay(
        date=local.date(),
        now=current,
        start=_naive_utc(midnight),
        end=_naive_utc(midnight + timedelta(days=1)),
        week_end=_naive_utc(midnight + timedelta(days=days_left)),
    )
