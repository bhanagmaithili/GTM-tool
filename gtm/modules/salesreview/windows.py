"""The review's windows (Weekly Sales Review requirement, draft 3): days in the workspace's time zone, counted the way Analytics counts them.

Weekly: the seven calendar days ending today, or the previous Monday to Sunday, so a review held on a Wednesday never shows this Monday to Wednesday.
Days are the VIEWER's own (S-1.8): the page sends the browser's time zone, and no other screen's window uses it. Monthly: the calendar month so far, or the month before.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from gtm.platform.errors import Unprocessable

Kind = Literal["last_7_days", "last_week", "this_month", "last_month"]
WEEKLY: tuple[str, ...] = ("last_7_days", "last_week")
MONTHLY: tuple[str, ...] = ("this_month", "last_month")
DEFAULT_WEEKLY, DEFAULT_MONTHLY = "last_7_days", "this_month"
LABELS = {
    "last_7_days": "Last 7 days", "last_week": "Last week (Mon to Sun)",
    "this_month": "This month so far", "last_month": "Last month",
}


@dataclass(frozen=True)
class Days:
    kind: str
    label: str
    start: date
    end: date  # inclusive


def of(kind: str, today: date) -> Days:
    """The first and last day of the window, today being the day in the viewer's time zone."""
    if kind == "last_7_days":
        start, end = today - timedelta(days=6), today
    elif kind == "last_week":
        end = today - timedelta(days=today.weekday() + 1)
        start = end - timedelta(days=6)
    elif kind == "this_month":
        start, end = today.replace(day=1), today
    elif kind == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
    else:
        raise Unprocessable(f"Unknown review window: {kind}.")
    return Days(kind, LABELS[kind], start, end)
