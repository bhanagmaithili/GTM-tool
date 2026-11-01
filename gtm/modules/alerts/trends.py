"""Is the team's activity falling? Meetings, calls and connected calls over the last four weeks against the four before.

Meetings fell from 284 in July to about 72 in October and nothing said so: each rep's numbers just looked like a quiet
week. This looks at the whole team once a week and tells the people named when any of the three falls by more than the
set share, as long as the earlier four weeks had enough to compare (going from 4 to 2 says nothing).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, DateTime, String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.window import midnight
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.reports.calls import CONNECTED_OUTCOMES

WINDOW = timedelta(days=28)
MINIMUM = 10
NOT_HELD = ("cancelled", "canceled", "rescheduled")
METRICS = (("meetings", "Client meetings"), ("calls", "Calls"), ("connected", "Connected calls"))

_meetings = table("meetings", column("id", UUID), column("scheduled_at", DateTime), column("status", String), column("is_internal", Boolean), column("external_source", String))
_calls = table("activities", column("type", String), column("created_at", DateTime), column("call_outcome", String))


async def counts(session: AsyncSession, start: datetime, end: datetime) -> dict[str, int]:
    """Client meetings (a tl;dv copy of a call isn't another meeting, and a cancelled one didn't happen), calls and connected calls."""
    m, a = _meetings, _calls
    meetings = await session.scalar(
        select(func.count()).where(m.c.scheduled_at >= start, m.c.scheduled_at < end, m.c.is_internal.is_not(True), m.c.id.not_in(hidden_ids()),
                                   m.c.external_source.is_distinct_from("tldv"), func.lower(func.coalesce(m.c.status, "scheduled")).not_in(NOT_HELD))
    )  # fmt: skip
    calls, connected = (
        await session.execute(
            select(func.count(), func.count().filter(func.lower(a.c.call_outcome).in_(CONNECTED_OUTCOMES)))
            .where(a.c.type == "call", a.c.created_at >= start, a.c.created_at < end)
        )
    ).one()
    return {"meetings": meetings or 0, "calls": calls or 0, "connected": connected or 0}


def falls(now: dict[str, int], before: dict[str, int], drop_percent: float) -> list[str]:
    """One line per measure that fell by at least ``drop_percent`` from an earlier count worth comparing."""
    lines = []
    for key, label in METRICS:
        then, latest = before[key], now[key]
        if then >= MINIMUM and latest <= then * (1 - drop_percent / 100):
            lines.append(f"{label}: {latest} in the last four weeks, down {round(100 - 100 * latest / then)}% from {then} in the four before")
    return lines


async def team_activity(session: AsyncSession, local: datetime, tz: Any, drop_percent: float) -> list[str]:
    """The falls over the four full weeks before this one (from Monday, in the team's time zone)."""
    end = midnight(local.date() - timedelta(days=local.weekday()), tz)
    return falls(await counts(session, end - WINDOW, end), await counts(session, end - 2 * WINDOW, end - WINDOW), drop_percent)
