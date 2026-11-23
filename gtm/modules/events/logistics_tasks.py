"""Tasks for logistics items that have an owner and a due date: a booth item, a traveller's arrangements, a shipment.

Only while the event tasks switch (event settings, off by default) is on. One open task per open item, found by its own key, so running this again changes
nothing; it follows the item's owner and due date; it is closed when the item is done. The other way round never happens: completing a task leaves the
item as it was, the item stays the source of truth. A task is made in the workspace of the person it is for (``checklist.task_workspace``). Sends nothing.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import checklist, config
from gtm.modules.events import logistics_templates as tpl
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventShipmentRecord, EventTravellerRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.platform.identity import UserRecord

# Booth: "Have it" and "Covered by the package" are done; to buy and to ship are not. Shipments: delivered (or sent back) is done.
BOOTH_DONE = frozenset({"have", "covered_by_package", "not_needed"})
SHIPMENT_DONE = frozenset({"delivered", "returned", "not_needed"})
PROMOTION_DONE = frozenset({"done", "not_needed"})


def task_key(kind: str, row_id: uuid.UUID) -> str:
    return f"event_logistics:{kind}:{row_id}"


def _traveller_open(row: EventTravellerRecord) -> bool:
    """Open while any item of the trip is still pending."""
    saved = row.items or {}
    return any((saved.get(key) or {}).get("status", "pending") == "pending" for key, _label in tpl.TRAVEL_ITEMS)


def _shipment_name(row: EventShipmentRecord) -> str:
    where = " to ".join(part for part in (row.from_place, row.to_place) if part)
    return f"Shipment: {row.items.strip().splitlines()[0][:80]}" if row.items and row.items.strip() else (f"Shipment {where}" if where else "Shipment")


async def close(session: AsyncSession, kind: str, row_id: uuid.UUID, now: datetime) -> None:
    """Close the item's open task (the item is done, or was removed)."""
    await session.execute(update(task_table).where(task_table.c.system_key == task_key(kind, row_id), task_table.c.status == "open").values(status="completed", completed_at=now, updated_at=now, system_key=task_key(kind, row_id) + checklist.CLOSED_BY_ITEM))


async def _one(session: AsyncSession, event: EventRecord, now: datetime, kind: str, row_id: uuid.UUID, *, name: str, owner_id: uuid.UUID | None, due: date | None, is_open: bool) -> int:
    if not is_open:
        await close(session, kind, row_id, now)
        return 0
    if owner_id is None or due is None:
        return 0  # nobody to give it to, or no date to put it under: no task
    key = task_key(kind, row_id)
    due_at = await checklist.due_at_for(session, owner_id, due)
    existing = (await session.execute(select(task_table.c.id, task_table.c.due_at, task_table.c.assigned_to_id, task_table.c.title).where(task_table.c.system_key == key, task_table.c.status == "open").limit(1))).first()
    title = f"{event.name}: {name}"[:500]
    if existing:
        if (existing.due_at, existing.assigned_to_id, existing.title) != (due_at, owner_id, title):
            await session.execute(update(task_table).where(task_table.c.id == existing.id).values(due_at=due_at, assigned_to_id=owner_id, title=title, updated_at=now))
        return 0
    if await checklist.ticked_and_unchanged(session, key, due_at, owner_id, due):
        return 0  # a person ticked it and nothing about the item changed
    await session.execute(task_table.insert().values(
        id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title=title, description=None, status="open", priority="medium", source=checklist.TASK_SOURCE,
        recommended_action=None, action_payload={"event_id": str(event.id), "logistics": kind, "row_id": str(row_id)}, system_key=key, due_at=due_at, assigned_to_id=owner_id, created_at=now, updated_at=now,
        workspace=await checklist.task_workspace(session, owner_id, event.workspace),
    ))  # fmt: skip
    return 1


async def sync(session: AsyncSession, event: EventRecord, now: datetime) -> int:
    """Bring the event's logistics tasks in line with its items. A no-op while the switch is off. The caller commits. Returns how many tasks were made."""
    if not (await config.get(session))["tasks_enabled"]:
        return 0
    made = 0
    off = frozenset(event.logistics_not_applicable or ())  # a Not Applicable section has nothing open in it
    for row in (await session.scalars(select(EventBoothItemRecord).where(EventBoothItemRecord.event_id == event.id))).all():
        made += await _one(session, event, now, "booth", row.id, name=row.name, owner_id=row.owner_id, due=row.due_date, is_open="booth" not in off and row.status not in BOOTH_DONE)
    for row in (await session.scalars(select(EventShipmentRecord).where(EventShipmentRecord.event_id == event.id))).all():
        made += await _one(session, event, now, "shipment", row.id, name=_shipment_name(row), owner_id=row.owner_id, due=row.due_date, is_open="shipments" not in off and row.status not in SHIPMENT_DONE)
    travellers = (await session.scalars(select(EventTravellerRecord).where(EventTravellerRecord.event_id == event.id))).all()
    people: dict[Any, str] = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({t.user_id for t in travellers})))).all()) if travellers else {}
    for row in travellers:
        made += await _one(session, event, now, "traveller", row.id, name=f"Travel for {people.get(row.user_id, 'the traveller')}", owner_id=row.user_id, due=row.due_date, is_open="travel" not in off and _traveller_open(row))
    return made
