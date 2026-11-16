"""Studio slot ``events.checklist`` (OFF): an agent that tailors a checklist to an event's package. Never needed: the checklist is built from the
template in the service layer. The slot ships disabled with no agent ID, so nothing starts until an admin sets it up.

The agent only SUGGESTS: its extra items are kept on the run and shown on the Checklist, and a person adds the ones they want. Nothing is added,
changed or closed by the answer itself.

In:  {event{name,type,date_start,date_end,city,region}, template_key, template_items[{key,stage,label,required}], package{covers[]}, owners{}, event_id}
Out: {items[{key,stage,title,owner_function,due_date,required,state open|covered_by_package}]}
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.events import checklist
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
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
    if await latest(session, event.id, active_only=True) is not None:
        raise Conflict("The checklist is already being tailored for this event.")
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


async def latest(session: AsyncSession, event_id: uuid.UUID, *, active_only: bool = False) -> StudioRunRecord | None:
    query = select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.request["event_id"].as_string() == str(event_id))
    if active_only:
        query = query.where(StudioRunRecord.status.in_(ACTIVE_RUN_STATES))
    return (await session.scalars(query.order_by(StudioRunRecord.queued_at.desc()).limit(1))).first()


async def suggestions(session: AsyncSession, event_id: uuid.UUID) -> tuple[str, list[dict[str, Any]], str | None]:
    """The last run's status, its extra items the checklist does not hold yet (by key or by label), and its error. Nothing is added by reading."""
    run = await latest(session, event_id)
    if run is None:
        return "none", [], None
    have = [i for i in await checklist.items(session, event_id)]
    keys, labels = {i.template_key for i in have if i.template_key}, {i.label.strip().lower() for i in have}
    fresh = [s for s in (run.counts or {}).get("suggested") or [] if s.get("key") not in keys and str(s.get("title", "")).strip().lower() not in labels]
    return run.status, fresh, run.error


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime | None = None, partial: bool = False) -> None:
    """Keep the extra items Studio proposes on the run, once, for a person to add from the Checklist. Items the event already has (by key) and items the
    package covers are left out. No checklist row is added, changed, closed or removed here."""
    at = now or datetime.utcnow()
    run.status, run.ended_at, run.error = status, at, error
    event = await session.get(EventRecord, uuid.UUID(str((run.request or {}).get("event_id")))) if (run.request or {}).get("event_id") else None
    if event is None or not output or run.ingested_at is not None:
        return
    have = {i.template_key for i in await checklist.items(session, event.id) if i.template_key}
    found: list[dict[str, Any]] = []
    for raw in output.get("items") or []:
        if not isinstance(raw, dict) or not raw.get("key") or not raw.get("title") or raw.get("stage") not in v.STATUSES:
            continue
        key = str(raw["key"])[:64]
        if key in have or raw.get("state") == "covered_by_package" or any(s["key"] == key for s in found):
            continue
        due = _day(raw.get("due_date"))
        found.append({"key": key, "stage": raw["stage"], "title": str(raw["title"])[:1000], "owner_function": raw.get("owner_function") if raw.get("owner_function") in v.FUNCTIONS else None, "due_date": due.isoformat() if due else None, "required": bool(raw.get("required"))})
    run.ingested_at = at
    run.counts = {**(run.counts or {}), "suggested": found, "partial": partial}
