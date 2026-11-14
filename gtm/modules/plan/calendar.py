"""The plan's calendar: months, fiscal quarters and years, business days, and how far into ramp someone is."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta


@dataclass(frozen=True)
class Span:
    start: date
    end: date  # inclusive
    label: str

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def _month_start(year: int, month: int) -> date:
    year += (month - 1) // 12
    return date(year, (month - 1) % 12 + 1, 1)


def _month_end(start: date) -> date:
    return _month_start(start.year, start.month + 1) - timedelta(days=1)


def month_of(day: date) -> Span:
    start = day.replace(day=1)
    return Span(start, _month_end(start), start.strftime("%B %Y"))


def week_of(day: date) -> Span:
    """The Monday-to-Sunday week holding ``day`` (the weekly meeting target's week)."""
    start = day - timedelta(days=day.weekday())
    end = start + timedelta(days=6)
    return Span(start, end, f"Week of {start.day} {start.strftime('%b')}")


def months_of(span: Span) -> list[Span]:
    out, start = [], span.start.replace(day=1)
    while start <= span.end:
        out.append(month_of(start))
        start = _month_start(start.year, start.month + 1)
    return out


def fiscal_year_of(day: date, start_month: int) -> Span:
    """The fiscal year holding ``day``, named for the calendar year it starts in (FY27 starts in April 2027 when the year starts in April)."""
    year = day.year if day.month >= start_month else day.year - 1
    start = date(year, start_month, 1)
    end = _month_start(year, start_month + 12) - timedelta(days=1)
    return Span(start, end, f"FY{start.year % 100:02d}")


def quarters_of(year: Span) -> list[Span]:
    starts = [_month_start(year.start.year, year.start.month + 3 * i) for i in range(4)]
    return [Span(s, _month_end(_month_start(s.year, s.month + 2)), f"Q{i + 1} {year.label}") for i, s in enumerate(starts)]


def quarter_of(day: date, start_month: int) -> tuple[int, Span]:
    """(index 0-3, the quarter) holding ``day``."""
    quarters = quarters_of(fiscal_year_of(day, start_month))
    index = next(i for i, q in enumerate(quarters) if q.contains(day))
    return index, quarters[index]


def next_quarter(day: date, start_month: int) -> tuple[int, Span]:
    _, current = quarter_of(day, start_month)
    return quarter_of(current.end + timedelta(days=1), start_month)


def add_months(moment: datetime, months: int) -> datetime:
    """The same day and time ``months`` later, on the month's last day when it's shorter."""
    first = _month_start(moment.year, moment.month + months)
    return moment.replace(year=first.year, month=first.month, day=min(moment.day, _month_end(first).day))


def add_business_days(day: date, count: int) -> date:
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def business_days(start: date, end: date) -> int:
    """Weekdays in [start, end]."""
    days, day = 0, start
    while day <= end:
        days += day.weekday() < 5
        day += timedelta(days=1)
    return days


def months_in(starts_on: date | None, day: date) -> int | None:
    """Which month of someone's time on the plan ``day`` falls in (1 = the month they started), or None without a start."""
    if starts_on is None:
        return None
    return (day.year - starts_on.year) * 12 + day.month - starts_on.month + 1
