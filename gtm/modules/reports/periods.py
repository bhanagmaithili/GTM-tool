"""Report periods: a pod's sales day, and the days a weekly or custom report covers.

A pod's sales day ends at its cutoff (06:00 India time for the US pod, so a night shift lands in one
day) and is labelled with the date in the label time zone (Chicago for the US pod), exactly as the
classic report and Settings → Reports define it. Times in and out are naive UTC, like the classic
columns they're compared with.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

PeriodType = Literal["daily", "weekly", "month_to_date", "prior_quarter", "custom"]


def _zone(name: object, default: str) -> ZoneInfo:
    try:
        return ZoneInfo(str(name or default))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(default)


@dataclass(frozen=True)
class Clock:
    """Where a pod's sales day starts and how it's named."""

    cutoff_tz: ZoneInfo
    cutoff: time
    label_tz: ZoneInfo

    @classmethod
    def from_settings(cls, block: dict[str, Any] | None, *, cutoff_tz: str = "Asia/Kolkata", cutoff_hour: int = 0, label_tz: str = "Asia/Kolkata") -> Clock:
        data = block or {}
        hour = int(data.get("cutoff_hour", cutoff_hour) or 0) % 24
        minute = int(data.get("cutoff_minute", 0) or 0) % 60
        return cls(cutoff_tz=_zone(data.get("cutoff_timezone"), cutoff_tz), cutoff=time(hour, minute), label_tz=_zone(data.get("report_label_timezone"), label_tz))

    def _naive(self, moment: datetime) -> datetime:
        return moment.astimezone(UTC).replace(tzinfo=None)

    def label_of_end(self, end: datetime) -> date:
        """A sales day is named by the label-zone date just before its closing cutoff."""
        return (end - timedelta(microseconds=1)).astimezone(self.label_tz).date()

    def window(self, day: date) -> tuple[datetime, datetime]:
        """The sales day labelled ``day``: [previous cutoff, cutoff) in naive UTC."""
        for offset in range(-2, 3):
            end = datetime.combine(day + timedelta(days=offset), self.cutoff, tzinfo=self.cutoff_tz)
            if self.label_of_end(end) == day:
                start = datetime.combine(day + timedelta(days=offset - 1), self.cutoff, tzinfo=self.cutoff_tz)
                return self._naive(start), self._naive(end)
        start = datetime.combine(day, time(0), tzinfo=self.label_tz)
        return self._naive(start), self._naive(start + timedelta(days=1))

    def day_of(self, moment: datetime) -> date:
        """The sales day a naive-UTC moment belongs to."""
        local = moment.replace(tzinfo=UTC).astimezone(self.cutoff_tz)
        end_day = local.date() if local.time() < self.cutoff else local.date() + timedelta(days=1)
        return self.label_of_end(datetime.combine(end_day, self.cutoff, tzinfo=self.cutoff_tz))

    def latest_day(self, now: datetime) -> date:
        """The latest sales day that has ended by ``now`` (naive UTC): the default for a preview."""
        local = now.replace(tzinfo=UTC).astimezone(self.cutoff_tz)
        end = datetime.combine(local.date(), self.cutoff, tzinfo=self.cutoff_tz)
        if end > local:
            end -= timedelta(days=1)
        return self.label_of_end(end)


@dataclass(frozen=True)
class Period:
    type: PeriodType
    start: date
    end: date

    def days(self) -> Iterator[date]:
        day = self.start
        while day <= self.end:
            yield day
            day += timedelta(days=1)

    @property
    def single_day(self) -> bool:
        return self.start == self.end

    @property
    def weekdays(self) -> int:
        return sum(1 for day in self.days() if day.weekday() < 5)

    @property
    def label(self) -> str:
        return self.start.isoformat() if self.single_day else f"{self.start.isoformat()} to {self.end.isoformat()}"


def period(kind: PeriodType, day: date, start: date | None = None, end: date | None = None) -> Period:
    if kind == "daily":
        return Period(kind, day, day)
    if kind == "weekly":
        return Period(kind, day - timedelta(days=day.weekday()), day)
    if kind == "month_to_date":
        return Period(kind, day.replace(day=1), day)
    if kind == "prior_quarter":
        # The three full months before the date's month, as the classic report has it (22 Aug: 1 May to 31 Jul).
        last = day.replace(day=1) - timedelta(days=1)
        first = last.replace(day=1)
        for _ in range(2):
            first = (first - timedelta(days=1)).replace(day=1)
        return Period(kind, first, last)
    if start is None or end is None or start > end:
        raise ValueError("A custom period needs a start on or before its end.")
    return Period(kind, start, end)


def business_days_before(day: date, count: int) -> list[date]:
    """The ``count`` weekdays before ``day`` (not including it), oldest first."""
    found: list[date] = []
    cursor = day - timedelta(days=1)
    while len(found) < count:
        if cursor.weekday() < 5:
            found.append(cursor)
        cursor -= timedelta(days=1)
    return list(reversed(found))
