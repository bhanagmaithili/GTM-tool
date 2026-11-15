"""The event checklist: generated from a template (the type's rows in event_checklist_templates, else the default), deterministic, no Studio.

Generating twice adds nothing (one item per template key). With ``tasks_enabled`` (event settings, off by default) each open item with an
owner also has one task on that person's My day, idempotent per item.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import config
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventChecklistItemRecord, EventChecklistTemplateRecord, EventRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

TASK_SOURCE = "events"


def task_key(item_id: uuid.UUID) -> str:
    return f"event_item:{item_id}"


async def template_for(session: AsyncSession, event_type: str) -> list[dict[str, Any]]:
    rows = (await session.scalars(select(EventChecklistTemplateRecord).where(EventChecklistTemplateRecord.type == event_type).order_by(EventChecklistTemplateRecord.sort, EventChecklistTemplateRecord.key))).all()
    if not rows:
        return v.DEFAULT_TEMPLATE
    return [{"stage": r.stage, "key": r.key, "label": r.label, "group": r.group, "offset_days": r.offset_days, "owner_function": r.owner_function, "required": r.required, "owner_kind": r.owner_kind} for r in rows]


async def owner_for(session: AsyncSession, event: EventRecord, function: str | None) -> uuid.UUID | None:
    """The marketing member whose function matches, else the event's owner."""
    if function in v.FUNCTIONS:
        found = await session.scalar(select(UserRecord.id).where(UserRecord.function.contains([function]), UserRecord.is_active.is_(True)).order_by(UserRecord.name, UserRecord.id).limit(1))
        if found:
            return found
    return event.owner_id


async def generate(session: AsyncSession, event: EventRecord, now: datetime) -> int:
    """Add the template's items this event doesn't have yet. Returns how many were added. The caller commits."""
    have = set((await session.scalars(select(EventChecklistItemRecord.template_key).where(EventChecklistItemRecord.event_id == event.id))).all())
    made = 0
    for sort, entry in enumerate(await template_for(session, event.type)):
        if entry["key"] in have:
            continue
        offset = entry.get("offset_days")
        due = event.date_start - timedelta(days=offset) if event.date_start and offset is not None else None
        session.add(EventChecklistItemRecord(
            id=uuid.uuid4(), event_id=event.id, stage=entry["stage"], group=entry.get("group"), label=entry["label"], status="pending", required=bool(entry.get("required")), owner_kind=entry.get("owner_kind") or "marketing",
            owner_id=await owner_for(session, event, entry.get("owner_function")), due_date=due, template_key=entry["key"], sort=sort, created_at=now, workspace=event.workspace,
        ))  # fmt: skip
        made += 1
    await session.flush()
    await sync_tasks(session, event, now)
    return made


async def items(session: AsyncSession, event_id: uuid.UUID) -> list[EventChecklistItemRecord]:
    return list((await session.scalars(select(EventChecklistItemRecord).where(EventChecklistItemRecord.event_id == event_id).order_by(EventChecklistItemRecord.sort, EventChecklistItemRecord.created_at))).all())


async def sync_tasks(session: AsyncSession, event: EventRecord, now: datetime) -> int:
    """One open task per open item that has an owner, when the switch is on. Idempotent. The caller commits."""
    if not (await config.get(session))["tasks_enabled"]:
        return 0
    made = 0
    for item in await items(session, event.id):
        if item.status in v.CLOSED_ITEM or item.owner_id is None:
            continue
        key = task_key(item.id)
        if await session.scalar(select(task_table.c.id).where(task_table.c.system_key == key, task_table.c.status == "open").limit(1)):
            continue
        due = datetime.combine(item.due_date, datetime.min.time()) if item.due_date else now
        await session.execute(task_table.insert().values(
            id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title=f"{event.name}: {item.label}"[:500], description=None, status="open", priority="medium", source=TASK_SOURCE,
            recommended_action=None, action_payload={"event_id": str(event.id), "item_id": str(item.id)}, system_key=key, due_at=due, assigned_to_id=item.owner_id, created_at=now, updated_at=now, workspace=event.workspace,
        ))  # fmt: skip
        made += 1
    return made


async def _close_task(session: AsyncSession, item_id: uuid.UUID, now: datetime) -> None:
    await session.execute(update(task_table).where(task_table.c.system_key == task_key(item_id), task_table.c.status == "open").values(status="completed", completed_at=now, updated_at=now))


async def change(
    session: AsyncSession, event: EventRecord, item_id: uuid.UUID, fields: dict[str, Any], now: datetime,
) -> EventChecklistItemRecord:
    """``fields`` holds only what the person set. The caller commits."""
    item = await session.get(EventChecklistItemRecord, item_id)
    if item is None or item.event_id != event.id:
        raise NotFound("That checklist item doesn't exist.")
    if "status" in fields:
        if fields["status"] not in v.ITEM_STATUSES:
            raise Unprocessable("That isn't a checklist status.")
        item.status = fields["status"]
        item.done_at = now if item.status in v.CLOSED_ITEM else None
        if item.status in v.CLOSED_ITEM:
            await _close_task(session, item.id, now)
    for key in ("owner_id", "due_date", "organiser_deadline", "owner_kind"):
        if key in fields:
            setattr(item, key, fields[key])
    if "label" in fields and (fields["label"] or "").strip():
        item.label = fields["label"].strip()
    if "owner_id" in fields and fields["owner_id"] is not None:
        await session.execute(update(task_table).where(task_table.c.system_key == task_key(item.id), task_table.c.status == "open").values(assigned_to_id=fields["owner_id"], updated_at=now))
    return item


async def add(session: AsyncSession, event: EventRecord, *, stage: str, label: str, group: str | None, required: bool, owner_kind: str = "marketing", owner_id: uuid.UUID | None, due_date: date | None, now: datetime) -> EventChecklistItemRecord:
    if stage not in v.STATUSES:
        raise Unprocessable("That isn't an event stage.")
    if not label.strip():
        raise Unprocessable("Say what needs doing.")
    last = max((i.sort for i in await items(session, event.id)), default=0)
    item = EventChecklistItemRecord(id=uuid.uuid4(), event_id=event.id, stage=stage, group=group, label=label.strip(), status="pending", required=required, owner_kind=owner_kind if owner_kind in ("marketing", "sales") else "marketing", owner_id=owner_id or event.owner_id, due_date=due_date, sort=last + 1, created_at=now, workspace=event.workspace)
    session.add(item)
    await session.flush()
    return item


def open_required(all_items: list[EventChecklistItemRecord], up_to: str) -> list[EventChecklistItemRecord]:
    """Required items of this stage and the ones before it that aren't done or covered."""
    limit = v.rank(up_to)
    return [i for i in all_items if i.required and i.status not in v.CLOSED_ITEM and i.stage in v.STATUSES and v.rank(i.stage) <= limit]
