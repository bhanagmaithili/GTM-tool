"""The event checklist: generated from a template (the type's rows in event_checklist_templates, else the default), deterministic, no Studio.

Generating twice adds nothing (one item per template key). With ``tasks_enabled`` (event settings, off by default) each open item with an
owner AND a due date also has one task on that person's My day, idempotent per item. Items with no due date get no task (a task due
"now" is noise); they get one as soon as a due date is set. The task's due date follows the item's. The item is the source of truth:
completing an item closes its task, completing a task never closes the item.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from typing import Any

from sqlalchemy import String, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import config
from gtm.modules.me import work_zone
from gtm.modules.sequences import engine as sequence_engine
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventChecklistItemHistoryRecord, EventChecklistItemRecord, EventChecklistTemplateRecord, EventRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

TASK_SOURCE = "events"


def task_key(item_id: uuid.UUID) -> str:
    return f"event_item:{item_id}"


def log(session: AsyncSession, item: EventChecklistItemRecord, kind: str, now: datetime, *, frm: str | None = None, to: str | None = None, comment: str | None = None, actor_id: uuid.UUID | None = None, source: str = "user", ref: str | None = None) -> None:
    """Append one line to the item's history (never edited or removed)."""
    session.add(EventChecklistItemHistoryRecord(id=uuid.uuid4(), item_id=item.id, event_id=item.event_id, kind=kind, from_value=frm, to_value=to, comment=(comment or "").strip() or None, actor_id=actor_id, source=source, ref=ref, at=now, workspace=item.workspace))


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
            id=uuid.uuid4(), event_id=event.id, stage=entry["stage"], group=entry.get("group"), label=entry["label"], status="pending", required=bool(entry.get("required")), owner_kind=entry.get("owner_kind") or "marketing", owner_function=entry.get("owner_function"),
            owner_id=await owner_for(session, event, entry.get("owner_function")), due_date=due, template_key=entry["key"], sort=sort, created_at=now, workspace=event.workspace,
        ))  # fmt: skip
        made += 1
    await session.flush()
    await sync_tasks(session, event, now)
    return made


async def items(session: AsyncSession, event_id: uuid.UUID) -> list[EventChecklistItemRecord]:
    return list((await session.scalars(select(EventChecklistItemRecord).where(EventChecklistItemRecord.event_id == event_id).order_by(EventChecklistItemRecord.sort, EventChecklistItemRecord.created_at))).all())


async def task_workspace(session: AsyncSession, owner_id: uuid.UUID, fallback: str) -> str:
    """The owner's workspace: someone who works in Marketing (the capability, which admins hold) gets the task in Marketing's My day and Tasks; everyone else keeps the event's."""
    from gtm.platform.identity import UserRecord, capabilities_for

    owner = await session.get(UserRecord, owner_id)
    return "marketing" if owner and "marketing_workspace" in await capabilities_for(session, owner.role, owner.id) else fallback


async def workspace_for_task_about(session: AsyncSession, event_id: uuid.UUID, assignee_id: uuid.UUID | None) -> str | None:
    """The workspace a hand-made task about an event takes (the assignee's, as for checklist tasks), or None when there is no such event."""
    event = await session.get(EventRecord, event_id)
    if event is None:
        return None
    return await task_workspace(session, assignee_id, event.workspace) if assignee_id else event.workspace


CLOSED_BY_ITEM = ":closed"  # a task the item itself closed gives up its key, so only a task a PERSON ticked holds it


TEAM_ZONE = "Asia/Kolkata"


async def zone_for(session: AsyncSession, owner_id: uuid.UUID | None) -> ZoneInfo:
    """The owner's own work zone (their profile), else the workspace zone, else India's (the team's)."""
    name = await work_zone.of_rep(session, owner_id)
    if not name:
        workspace = (await sequence_engine.settings(session)).get("workspace_timezone")
        name = workspace if workspace and workspace != "UTC" else TEAM_ZONE
    try:
        return ZoneInfo(name)
    except Exception:  # a zone this machine does not know: the team's
        return ZoneInfo(TEAM_ZONE)


async def due_at_for(session: AsyncSession, owner_id: uuid.UUID | None, due: date) -> datetime:
    """When a task for an item due on ``due`` falls due: the END of that day (23:59:59) in the owner's own zone (see zone_for).

    Stored the way every task time is: UTC without a zone. Midnight UTC made a task due on its own day read 'overdue' by lunchtime in India.
    """
    return datetime.combine(due, time(23, 59, 59), tzinfo=await zone_for(session, owner_id)).astimezone(UTC).replace(tzinfo=None)


def local_due_date(due_at: datetime, zone: ZoneInfo) -> date:
    """The calendar day a task's stored (UTC) due time falls on in ``zone``. A task still at midnight UTC (made the old way) is that date."""
    if due_at.time() == time.min:
        return due_at.date()
    return due_at.replace(tzinfo=UTC).astimezone(zone).date()


async def ticked_and_unchanged(session: AsyncSession, key: str, due: datetime, owner_id: uuid.UUID | None, due_date: date | None = None) -> bool:
    """A person ticked this item's task and the item's owner and due date are still what the task had: the task must not come back.
    It returns once the owner or due date changes (a new task is made then). A task made before due times moved to the end of the day (midnight UTC) counts as the same due date."""
    last = (await session.execute(select(task_table.c.due_at, task_table.c.assigned_to_id).where(task_table.c.system_key == key, task_table.c.status == "completed").order_by(task_table.c.completed_at.desc().nullslast()).limit(1))).first()
    if last is None or last.assigned_to_id != owner_id:
        return False
    legacy = due_date is not None and last.due_at == datetime.combine(due_date, time.min)
    return last.due_at == due or legacy


async def sync_tasks(session: AsyncSession, event: EventRecord, now: datetime) -> int:
    """One open task per open item that has an owner AND a due date, when the switch is on. Idempotent, a no-op while the switch is off.

    Undated items are left out of Tasks until they have a due date. An existing open task follows its item's owner and due date. The caller commits.
    Returns how many tasks were created.
    """
    if not (await config.get(session))["tasks_enabled"]:
        return 0
    made = 0
    for item in await items(session, event.id):
        if item.status in v.CLOSED_ITEM or item.owner_id is None or item.due_date is None:
            continue
        key = task_key(item.id)
        due = await due_at_for(session, item.owner_id, item.due_date)
        existing = (await session.execute(select(task_table.c.id, task_table.c.due_at, task_table.c.assigned_to_id).where(task_table.c.system_key == key, task_table.c.status == "open").limit(1))).first()
        if existing:
            if existing.due_at != due or existing.assigned_to_id != item.owner_id:
                await session.execute(update(task_table).where(task_table.c.id == existing.id).values(due_at=due, assigned_to_id=item.owner_id, updated_at=now))
            continue
        if await ticked_and_unchanged(session, key, due, item.owner_id, item.due_date):
            continue
        await session.execute(task_table.insert().values(
            id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title=f"{event.name}: {item.label}"[:500], description=None, status="open", priority="medium", source=TASK_SOURCE,
            recommended_action=None, action_payload={"event_id": str(event.id), "item_id": str(item.id)}, system_key=key, due_at=due, assigned_to_id=item.owner_id, created_at=now, updated_at=now, workspace=await task_workspace(session, item.owner_id, event.workspace),
        ))  # fmt: skip
        made += 1
    from gtm.modules.events import logistics_tasks  # the booth, travel and shipment items are synced with the checklist

    return made + await logistics_tasks.sync(session, event, now)


async def recompute_dues(session: AsyncSession, event: EventRecord, old_start: date | None, now: datetime) -> int:
    """The event's start date was set or changed: move the due dates still on the template default.

    Only open items made from a template entry that has an offset, whose due date is empty or equals the old default (old start minus the offset),
    are moved. A due date a person typed (anything else) is never touched. Returns how many moved. The caller commits.
    """
    if event.date_start is None or event.date_start == old_start:
        return 0
    offsets = {e["key"]: e.get("offset_days") for e in await template_for(session, event.type)}
    moved = 0
    for item in await items(session, event.id):
        offset = offsets.get(item.template_key) if item.template_key else None
        if offset is None or item.status in v.CLOSED_ITEM:
            continue
        if item.due_date is not None and (old_start is None or item.due_date != old_start - timedelta(days=offset)):
            continue
        new_due = event.date_start - timedelta(days=offset)
        if item.due_date != new_due:
            item.due_date = new_due
            moved += 1
    await session.flush()
    await sync_tasks(session, event, now)
    return moved


async def _close_task(session: AsyncSession, item_id: uuid.UUID, now: datetime) -> None:
    await session.execute(update(task_table).where(task_table.c.system_key == task_key(item_id), task_table.c.status == "open").values(status="completed", completed_at=now, updated_at=now, system_key=task_key(item_id) + CLOSED_BY_ITEM))


async def change(
    session: AsyncSession, event: EventRecord, item_id: uuid.UUID, fields: dict[str, Any], now: datetime, *, actor_id: uuid.UUID | None = None, source: str = "user", comment: str | None = None,
) -> EventChecklistItemRecord:
    """``fields`` holds only what the person set. Every change is written to the item's history. The caller commits."""
    item = await session.get(EventChecklistItemRecord, item_id)
    if item is None or item.event_id != event.id:
        raise NotFound("That checklist item doesn't exist.")
    if "status" in fields:
        if fields["status"] not in v.ITEM_STATUSES:
            raise Unprocessable("That isn't a checklist status.")
        before = item.status
        if fields["status"] != before:
            reopened = before in v.CLOSED_ITEM and fields["status"] not in v.CLOSED_ITEM
            item.status = fields["status"]
            item.done_at, item.done_by_id = (now, actor_id) if item.status in v.CLOSED_ITEM else (None, None)
            log(session, item, "reopened" if reopened else "status", now, frm=before, to=item.status, comment=comment, actor_id=actor_id, source=source)
            comment = None
            if item.status in v.CLOSED_ITEM:
                await _close_task(session, item.id, now)
    if "owner_id" in fields and fields["owner_id"] != item.owner_id:
        log(session, item, "reassigned", now, frm=str(item.owner_id) if item.owner_id else None, to=str(fields["owner_id"]) if fields["owner_id"] else None, actor_id=actor_id, source=source)
        item.owner_id = fields["owner_id"]
        if fields["owner_id"] is not None:
            await session.execute(update(task_table).where(task_table.c.system_key == task_key(item.id), task_table.c.status == "open").values(assigned_to_id=fields["owner_id"], updated_at=now))
    if "owner_kind" in fields and fields["owner_kind"] and fields["owner_kind"] != item.owner_kind:
        # Passing an item between Sales and Marketing is a handoff, written as its own step with the state it is in.
        log(session, item, "handoff", now, frm=item.owner_kind, to=fields["owner_kind"], comment=f"state: {item.status}", actor_id=actor_id, source=source)
        item.owner_kind = fields["owner_kind"]
    for key in ("due_date", "organiser_deadline"):
        if key in fields:
            setattr(item, key, fields[key])
    if fields.keys() & {"status", "owner_id", "due_date"}:
        await session.flush()
        await sync_tasks(session, event, now)
    if "label" in fields and (fields["label"] or "").strip():
        item.label = fields["label"].strip()
    if comment and comment.strip():
        log(session, item, "comment", now, comment=comment, actor_id=actor_id, source=source)
    return item


async def comment(session: AsyncSession, event: EventRecord, item_id: uuid.UUID, text: str, actor_id: uuid.UUID, now: datetime) -> None:
    item = await session.get(EventChecklistItemRecord, item_id)
    if item is None or item.event_id != event.id:
        raise NotFound("That checklist item doesn't exist.")
    if not text.strip():
        raise Unprocessable("Write the comment.")
    log(session, item, "comment", now, comment=text, actor_id=actor_id)


async def reconcile_from_tasks(session: AsyncSession, event: EventRecord, now: datetime) -> int:
    """NOT called by the event page any more (Rakesh, 16 Nov): completing a task does not close the item, the item is the source of truth.
    Kept only as an explicit tool that marks items done whose task was completed."""
    rows = (await session.execute(
        select(EventChecklistItemRecord, task_table.c.completed_at, task_table.c.assigned_to_id)
        .join(task_table, task_table.c.system_key == func.concat("event_item:", cast(EventChecklistItemRecord.id, String)))
        .where(EventChecklistItemRecord.event_id == event.id, EventChecklistItemRecord.status.not_in(tuple(v.CLOSED_ITEM)), task_table.c.status == "completed")
    )).all()  # fmt: skip
    for item, completed_at, assignee in rows:
        await change(session, event, item.id, {"status": "done"}, completed_at or now, actor_id=assignee, source="task")
    return len(rows)


def progress(items: list[EventChecklistItemRecord]) -> dict[str, Any]:
    """Done over total, overall, by stage and by area (the item's owner function)."""

    def count(rows: list[EventChecklistItemRecord]) -> dict[str, int]:
        done = sum(1 for i in rows if i.status in v.CLOSED_ITEM)
        return {"done": done, "total": len(rows), "percent": round(100 * done / len(rows)) if rows else 0}

    stages = {s: count([i for i in items if i.stage == s]) for s in v.STATUSES}
    areas = {a: count([i for i in items if (i.owner_function or "other") == a]) for a in dict.fromkeys(i.owner_function or "other" for i in items)}
    return {"overall": count(items), "by_stage": stages, "by_area": areas}


async def add(session: AsyncSession, event: EventRecord, *, stage: str, label: str, group: str | None, required: bool, owner_kind: str = "marketing", owner_id: uuid.UUID | None, due_date: date | None, now: datetime) -> EventChecklistItemRecord:
    if stage not in v.STATUSES:
        raise Unprocessable("That isn't an event stage.")
    if not label.strip():
        raise Unprocessable("Say what needs doing.")
    last = max((i.sort for i in await items(session, event.id)), default=0)
    item = EventChecklistItemRecord(id=uuid.uuid4(), event_id=event.id, stage=stage, group=group, label=label.strip(), status="pending", required=required, owner_kind=owner_kind if owner_kind in ("marketing", "sales") else "marketing", owner_id=owner_id or event.owner_id, due_date=due_date, sort=last + 1, created_at=now, workspace=event.workspace)
    session.add(item)
    await session.flush()
    log(session, item, "status", now, to="pending", comment="Added")
    await session.flush()
    await sync_tasks(session, event, now)
    return item


def open_required(all_items: list[EventChecklistItemRecord], up_to: str) -> list[EventChecklistItemRecord]:
    """Required items of this stage and the ones before it that aren't done or covered."""
    limit = v.rank(up_to)
    return [i for i in all_items if i.required and i.status not in v.CLOSED_ITEM and i.stage in v.STATUSES and v.rank(i.stage) <= limit]
