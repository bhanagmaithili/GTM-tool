"""A channel that points at another motion (Ask 25): the Be there "Events" channel reads the Events motion instead of holding numbers of its own.

Read-only: it counts the Events module's own rows (events and their checklist items) and writes nothing. Partnerships events are not counted. Its "See Events tab" state
counts as Running.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.schemas import PlanPointer, PlanPointerEvent

_events = table("events", column("id", UUID), column("name"), column("date_start"), column("date_end"), column("workspace"))
_items = table("event_checklist_items", column("event_id", UUID), column("status"), column("workspace"))
_CLOSED = ("done", "covered_by_package", "not_needed")  # the Events module's closed checklist statuses
_SEEN = ("sales", "marketing")  # Partnerships events are not shown on the Marketing panel


async def summary(session: AsyncSession, motion_key: str, motion_name: str, today: date) -> PlanPointer:
    live = (_events.c.workspace.in_(_SEEN)) & (func.coalesce(_events.c.date_end, _events.c.date_start) >= today)
    rows = (await session.execute(select(_events.c.id, _events.c.name, _events.c.date_start).where(live).order_by(_events.c.date_start.asc().nulls_last()))).all()
    ids = [r.id for r in rows]
    total = done = 0
    if ids:
        counted = (await session.execute(select(func.count(), func.count().filter(_items.c.status.in_(_CLOSED))).where(_items.c.event_id.in_(ids), _items.c.workspace.in_(_SEEN)))).one()
        total, done = counted[0], counted[1]
    first = rows[0] if rows else None
    return PlanPointer(motion_key=motion_key, motion_name=motion_name, events=len(rows), next_event=PlanPointerEvent(name=first.name, starts=first.date_start) if first else None,
                       checklist_done=done, checklist_total=total)
