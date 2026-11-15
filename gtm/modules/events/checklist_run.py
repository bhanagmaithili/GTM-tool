"""Studio slot ``events.checklist`` (OFF): an agent that tailors a checklist to an event's package. Never needed: the checklist is built from the
template in the service layer. The slot ships disabled with no agent ID, so nothing starts until an admin sets it up.

In:  {event{name,type,date_start,date_end,city,region}, template_key, template_items[{key,stage,label,required}], package{covers[]}, owners{}, event_id}
Out: {items[{key,stage,title,owner_function,due_date,required,state open|covered_by_package}]}
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.events import checklist
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventChecklistItemRecord, EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict

SLOT = "events.checklist"


async def usable_slot(session: AsyncSession) -> StudioJobSlotRecord | None:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot if slot is not None and slot.ready else None


async def queue(session: AsyncSession, event: EventRecord, now: datetime, *, started_by: uuid.UUID | None = None, covers: list[str] | None = None) -> StudioRunRecord:
    """Put a tailoring run in line. The caller commits."""
    slot = await usable_slot(session)
    if slot is None:
        raise Conflict(f"The {SLOT} slot is switched off or has no agent ID.")
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[],
        request={"event_id": str(event.id), "covers": covers or []},
    )  # fmt: skip
    session.add(run)
    await session.flush()
    return run


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    event = await session.get(EventRecord, uuid.UUID(str((run.request or {}).get("event_id"))))
    if event is None:
        raise StudioError("That event was deleted before its checklist run started.")
    data = {
        "event_id": str(event.id),
        "event": {"name": event.name, "type": event.type, "date_start": event.date_start.isoformat() if event.date_start else None, "date_end": event.date_end.isoformat() if event.date_end else None, "city": event.city, "region": event.location},
        "template_key": event.type,
        "template_items": [{"key": t["key"], "stage": t["stage"], "label": t["label"], "required": t["required"]} for t in await checklist.template_for(session, event.type)], "package": {"covers": (run.request or {}).get("covers") or []}, "owners": {"owner_id": str(event.owner_id) if event.owner_id else None},
    }
    return {"data": json.dumps(data, default=str)}


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime | None = None, partial: bool = False) -> None:
    """Take in the items Studio proposes: new ones are added, ones the event has are only marked covered. Nothing is removed or reopened."""
    at = now or datetime.utcnow()
    run.status, run.ended_at, run.error = status, at, error
    event = await session.get(EventRecord, uuid.UUID(str((run.request or {}).get("event_id")))) if (run.request or {}).get("event_id") else None
    if event is None or not output or run.ingested_at is not None:
        return
    have = {i.template_key: i for i in await checklist.items(session, event.id) if i.template_key}
    added = covered = 0
    for raw in output.get("items") or []:
        if not isinstance(raw, dict) or not raw.get("key") or not raw.get("title") or raw.get("stage") not in v.STATUSES:
            continue
        key = str(raw["key"])[:64]
        done = raw.get("state") == "covered_by_package"
        if key in have:
            if done and have[key].status == "pending":
                have[key].status, have[key].done_at = "covered_by_package", at
                covered += 1
            continue
        owner = await checklist.owner_for(session, event, raw.get("owner_function"))
        session.add(EventChecklistItemRecord(
            id=uuid.uuid4(), event_id=event.id, stage=raw["stage"], label=str(raw["title"]), status="covered_by_package" if done else "pending", required=bool(raw.get("required")),
            owner_id=owner, owner_function=raw.get("owner_function"), due_date=_day(raw.get("due_date")), template_key=key, sort=1000 + added, done_at=at if done else None, created_at=at, workspace=event.workspace,
        ))  # fmt: skip
        added += 1
    await session.flush()
    await checklist.sync_tasks(session, event, at)
    run.ingested_at = at
    run.counts = {**(run.counts or {}), "added": added, "covered": covered, "partial": partial}
