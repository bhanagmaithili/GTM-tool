"""My event deliverables: what is due for the signed-in person, in buckets Overdue / Due today / Next 14 days. Read only; sends nothing, writes nothing.

Two sources, one list: the person's open event tasks (tasks table, entity_type "event", source "events") and the open checklist items they own that have a due date.
The items count even while ``tasks_enabled`` is off. An item that already has its task on the list is shown once, as the task. Each row names its event and links to its page.
Only the caller's own rows, in the caller's workspace (``checklist.task_workspace``: Marketing people see Marketing's, everyone else Sales').
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import checklist
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventChecklistItemRecord, EventRecord
from gtm.modules.events.deliverables_schemas import DeliverableRow, MyDeliverables
from gtm.modules.outreach.system_tasks import tasks as task_table

WINDOW_DAYS = 14


def _bucket(due: date, today: date) -> str | None:
    if due < today:
        return "overdue"
    if due == today:
        return "due_today"
    return "next_14_days" if due <= today + timedelta(days=WINDOW_DAYS) else None


async def build(session: AsyncSession, user_id: uuid.UUID, today: date, workspace: str | None = None) -> MyDeliverables:
    own = await checklist.task_workspace(session, user_id, "sales")
    ws = workspace or own
    rows: list[DeliverableRow] = []
    shown_items: set[str] = set()
    task_rows = (await session.execute(
        select(task_table.c.id, task_table.c.title, task_table.c.due_at, task_table.c.system_key, EventRecord.id.label("event_id"), EventRecord.name)
        .join(EventRecord, EventRecord.id == task_table.c.entity_id)
        .where(task_table.c.entity_type == "event", task_table.c.source == checklist.TASK_SOURCE, task_table.c.status == "open", task_table.c.assigned_to_id == user_id, task_table.c.workspace == ws, task_table.c.due_at.is_not(None))
    )).all()
    zone = await checklist.zone_for(session, user_id)
    for t in task_rows:
        local_due = checklist.local_due_date(t.due_at, zone)
        bucket = _bucket(local_due, today)
        if bucket is None:
            continue
        shown_items.add(t.system_key or "")
        label = t.title[len(t.name) + 2:] if t.title.startswith(f"{t.name}: ") else t.title
        rows.append(DeliverableRow(kind="task", id=t.id, title=label, due=local_due, bucket=bucket, event_id=t.event_id, event_name=t.name, task_id=t.id))
    if ws == own:  # an item's task would be in the owner's workspace, so the items belong to the owner's own list
        item_rows = (await session.execute(
            select(EventChecklistItemRecord, EventRecord.name)
            .join(EventRecord, EventRecord.id == EventChecklistItemRecord.event_id)
            .where(EventChecklistItemRecord.owner_id == user_id, EventChecklistItemRecord.due_date.is_not(None), EventChecklistItemRecord.status.not_in(v.CLOSED_ITEM))
        )).all()
        for item, name in item_rows:
            bucket = _bucket(item.due_date, today)
            if bucket is None or checklist.task_key(item.id) in shown_items:
                continue
            rows.append(DeliverableRow(kind="item", id=item.id, title=item.label, due=item.due_date, bucket=bucket, event_id=item.event_id, event_name=name, item_id=item.id))
    rows.sort(key=lambda r: (r.due, r.event_name.lower(), r.title.lower()))
    return MyDeliverables(
        workspace=ws, today=today, overdue=[r for r in rows if r.bucket == "overdue"], due_today=[r for r in rows if r.bucket == "due_today"], next_14_days=[r for r in rows if r.bucket == "next_14_days"],
    )
