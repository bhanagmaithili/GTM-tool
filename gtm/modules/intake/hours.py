"""A rep's working hours, and adding working hours to a moment (the pickup clock).

The clock only runs inside the rep's hours, on their working days, in their own time zone. A
shift may cross midnight (a US-hours shift worked from India, say 19:00 to 04:00); it belongs to
the day it starts. Times are naive UTC in and out, like the classic columns they're compared with.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Schedule:
    timezone: str = "Asia/Kolkata"
    start: time = time(9)
    end: time = time(18)
    days: frozenset[int] = frozenset(range(5))  # Monday is 0

    @classmethod
    def parse(cls, raw: object, fallback: Schedule | None = None) -> Schedule:
        """From stored settings ({"timezone", "start": "09:00", "end": "18:00", "days": ["mon", ...]}); bad parts fall back."""
        base = fallback or cls()
        data = raw if isinstance(raw, dict) else {}

        def clock(value: object, default: time) -> time:
            try:
                hour, minute = str(value).split(":")
                return time(int(hour), int(minute))
            except (ValueError, TypeError):
                return default

        days = frozenset(DAYS.index(d) for d in data.get("days", []) if d in DAYS) if isinstance(data.get("days"), list) else base.days
        zone = data.get("timezone") if isinstance(data.get("timezone"), str) else base.timezone
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            zone = base.timezone
        return cls(timezone=zone, start=clock(data.get("start"), base.start), end=clock(data.get("end"), base.end), days=days or base.days)

    def windows(self, first: date):
        """The shifts from the day before ``first`` onward, as (start, end) in UTC; a shift ending at or before its start ends next day."""
        zone = ZoneInfo(self.timezone)
        day = first - timedelta(days=1)
        while True:
            if day.weekday() in self.days:
                start = datetime.combine(day, self.start, tzinfo=zone)
                end = datetime.combine(day + timedelta(days=1) if self.end <= self.start else day, self.end, tzinfo=zone)
                yield start.astimezone(UTC), end.astimezone(UTC)
            day += timedelta(days=1)


def add_working_hours(start: datetime, hours: float, schedule: Schedule) -> datetime:
    """The moment ``hours`` of the rep's working time have passed since ``start`` (naive UTC in and out)."""
    cursor = start.replace(tzinfo=UTC)
    remaining = timedelta(hours=hours)
    local_day = cursor.astimezone(ZoneInfo(schedule.timezone)).date()
    for count, (window_start, window_end) in enumerate(schedule.windows(local_day)):
        if count > 800:  # more than two years of shifts: the schedule has no working time
            break
        if window_end <= cursor:
            continue
        cursor = max(cursor, window_start)
        available = window_end - cursor
        if remaining <= available:
            return (cursor + remaining).replace(tzinfo=None)
        remaining -= available
        cursor = window_end
    return (start + timedelta(hours=hours)).replace(tzinfo=None)
