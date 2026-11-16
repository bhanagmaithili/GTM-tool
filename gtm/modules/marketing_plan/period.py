"""The period switch (4.1): this week (Monday to Sunday), this month, this quarter, as half-open ranges of naive UTC datetimes like the tasks table."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from gtm.platform.errors import Unprocessable


def bounds(period: str, today: date) -> tuple[datetime, datetime]:
    if period == "week":
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=7)
    elif period == "month":
        start = today.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    elif period == "quarter":
        month = 3 * ((today.month - 1) // 3) + 1
        start = date(today.year, month, 1)
        end = date(today.year + (month == 10), (month + 3 - 1) % 12 + 1, 1)
    else:
        raise Unprocessable("Period is week, month or quarter.")
    return datetime(start.year, start.month, start.day), datetime(end.year, end.month, end.day)


def label(period: str, start: datetime, end: datetime) -> str:
    last = end - timedelta(days=1)
    return f"{start:%-d %b} to {last:%-d %b %Y}"
