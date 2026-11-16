"""How a repeating Marketing task repeats, and the park gate on a channel's recurring items.

Rhythms (Control panel Ask 4): every week, every fortnight, twice a week (every 3 days), three times a week (every 2 days) and every month (monthly upkeep). The next one
is due that long after the previous DUE date (not the day it was finished), so a late one does not slide the rest.

The park gate: while a channel is parked or blocked, finishing a recurring item of that channel makes no next one. Restarting the channel makes the next one for each
series that was left without an open item, so nothing is lost and nothing is invented while the channel is stopped.
"""
from __future__ import annotations

import calendar
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

Recurrence = Literal["weekly", "fortnightly", "twice_weekly", "three_weekly", "monthly"]
RECURRENCES = ("weekly", "fortnightly", "twice_weekly", "three_weekly", "monthly")
LABELS = {"weekly": "Every week", "fortnightly": "Every fortnight", "twice_weekly": "Twice a week", "three_weekly": "Three times a week", "monthly": "Every month"}
_DAYS = {"weekly": 7, "fortnightly": 14, "twice_weekly": 3, "three_weekly": 2}
STOPPED = ("parked", "blocked")

_channels = table("mp_channel", column("motion_id", UUID), column("name"), column("state"))
_motions = table("mp_motion", column("id", UUID), column("key"), column("program_value"))


def next_due(due: datetime | None, recurrence: str, finished: datetime) -> datetime:
    """The next due date after the previous one (after the finishing day when it had none); a month is a calendar month, the day clamped to its end."""
    base = due or finished
    if recurrence in _DAYS:
        return base + timedelta(days=_DAYS[recurrence])
    month = base.month % 12 + 1
    year = base.year + (1 if base.month == 12 else 0)
    return base.replace(year=year, month=month, day=min(base.day, calendar.monthrange(year, month)[1]))


async def channel_stopped(session: AsyncSession, program: str | None, channel: str | None) -> bool:
    """True when the item's channel (found by the motion's program and the channel's name) is parked or blocked."""
    if not program or not channel:
        return False
    state = await session.scalar(
        select(_channels.c.state).select_from(_channels.join(_motions, _channels.c.motion_id == _motions.c.id))
        .where(_channels.c.name == channel, (_motions.c.program_value == program) | ((_motions.c.program_value.is_(None)) & (_motions.c.key == program))))
    return state in STOPPED
