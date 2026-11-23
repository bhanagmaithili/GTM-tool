"""The "assigned in the last N days" window of the Accounts and Prospects lists (feedback item 1).

A rolling window counted back from the moment of the request, not from a calendar day, so it reads the same in India and in the US. The lists
take the cut-off itself (a datetime); only the API turns "last 30 days" into one, so tests give a fixed ``now``.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from enum import IntEnum

from gtm.platform.types import utc_now_naive



class AssignedWithin(IntEnum):
    """The windows the lists offer, in days (an IntEnum so the query string's "30" is read as 30)."""

    WEEK = 7
    MONTH = 30
    QUARTER = 90


def assigned_cutoff(days: int | None, now: datetime | None = None) -> datetime | None:
    """Assigned at or after this moment counts; None when no window was asked for."""
    return None if days is None else (now or utc_now_naive()) - timedelta(days=int(days))
