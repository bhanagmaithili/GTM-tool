"""Event tasks: bring every event's tasks in line with its owned, dated items (idempotent).

Tasks are made when an item is generated or changed. Two things were missing: turning the switch on did not look at the items already there,
and nothing looked again later. ``sweep`` runs the same sync for every event. It does nothing while the switch is off, makes no duplicate
(one open task per item key), and a task a person ticked is not recreated (the tick rule). The caller commits.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import checklist, config
from gtm.modules.events.models import EventRecord


async def sweep(session: AsyncSession, now: datetime) -> dict[str, int]:
    if not (await config.get(session))["tasks_enabled"]:
        return {"switch_on": 0, "events": 0, "tasks_made": 0}
    made = 0
    events = (await session.scalars(select(EventRecord))).all()
    for event in events:
        made += await checklist.sync_tasks(session, event, now)
    return {"switch_on": 1, "events": len(events), "tasks_made": made}
