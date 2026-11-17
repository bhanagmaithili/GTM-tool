"""The ONE rule for "overdue" on the Control panel and My day (X-11): every open or waiting-for-approval Marketing task whose due date has passed.

Not limited to the selected period, and no ``program IS NOT NULL`` filter: event, measure, audit, lead and brief tasks that file under no motion count too.
(No ``system_key`` prefix is needed to include them: the rule excludes nothing by source. ``source_kind`` below only names where a task came from.)
The period still scopes the *done* and *due* figures, never overdue. "Open" means status ``open`` or ``needs_approval`` (a past-due task parked for approval is still late, Marketing agent decision 17 Nov);
a done or dismissed task is not overdue. My day (``myday.marketing_items``) groups exactly these rows as "overdue".

SWAP POINT: when ``gtm.modules.myday.marketing`` (branch 1 of X-11) is on main, ``count_overdue`` becomes the one-line
``return sum(1 for i in await my_items_all(...) if i.group == "overdue")`` or ``team_load(session, now)`` summed; ``overdue_open_filter`` and ``is_overdue`` stay the
rule for the two list queries (attention card, panel list) until they are moved too. Keep the three in step: a number on the panel must equal the list it opens.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

OPEN = "open"
OPEN_STATUSES = (OPEN, "needs_approval")


def is_overdue(status: str | None, due_at: datetime | None, now: datetime) -> bool:
    """The rule on one row already in memory."""
    return status in OPEN_STATUSES and due_at is not None and due_at < now


def overdue_open_filter(now: datetime) -> list[ColumnElement]:
    """The same rule as SQL conditions on ``tasks`` (to be passed to ``.where(*...)``)."""
    from gtm.modules.tasks.repo import tasks  # lazy, like items.py: the task repo imports half the app

    return [tasks.c.workspace == workspace.MARKETING, tasks.c.status.in_(OPEN_STATUSES), tasks.c.due_at.is_not(None), tasks.c.due_at < now]


async def count_overdue(session: AsyncSession, now: datetime | None = None) -> int:
    """How many open (or waiting-for-approval) Marketing tasks are past due, whatever the period, program or source."""
    from gtm.modules.tasks.repo import tasks

    return int(await session.scalar(select(func.count()).select_from(tasks).where(*overdue_open_filter(now or utc_now_naive()))) or 0)


def source_kind(system_key: str | None) -> str:
    """Where a task came from, from its ``system_key`` prefix (``event_item:...`` -> ``event_item``); a hand-made task has none."""
    return system_key.split(":", 1)[0] if system_key and ":" in system_key else "task"
