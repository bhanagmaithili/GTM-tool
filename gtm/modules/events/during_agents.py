"""Studio slots ``events.debrief`` and ``events.brief_pack`` (agents, shipped DISABLED with no agent ID).

events.debrief  in  {event_id, day, leads[{lead_id,status,rating,note}], transcript}
                out {leads[{lead_id,status,rating,next_step,persona_to_pursue}]}
  The finish handler only PROPOSES: each answer becomes a suggestion row that a person applies on the debrief screen. No lead is changed.
events.brief_pack  in  {event_id, event, traveller{user_id,name}, schedule[], expected_guests[], booth{}, logistics{}}
                   out {sections[{title, body}]}
  The finish handler stores the brief as a draft document. Nothing is sent.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.events import during_debrief as debrief
from gtm.modules.events.brief_pack_data import live_logistics
from gtm.modules.events.during_models import EventBriefDraftRecord, EventDebriefSuggestionRecord, EventLeadDetailRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict
from gtm.platform.identity import UserRecord

DEBRIEF, BRIEF_PACK = "events.debrief", "events.brief_pack"
SLOTS = frozenset({DEBRIEF, BRIEF_PACK})
RATINGS = ("hot", "warm", "cold")
STATUSES = ("demo_scheduled", "cold", "no_show", "marketing_lead", "pending", "rejected")


async def usable_slot(session: AsyncSession, key: str) -> StudioJobSlotRecord | None:
    slot = await session.get(StudioJobSlotRecord, key)
    return slot if slot is not None and slot.ready else None


async def queue(session: AsyncSession, key: str, event: EventRecord, request: dict[str, Any], now: datetime, *, started_by: uuid.UUID | None = None) -> StudioRunRecord:
    """Put a run in line for the tick. The caller commits."""
    slot = await usable_slot(session, key)
    if slot is None:
        raise Conflict(f"The {key} slot is switched off or has no agent ID.")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[],
                          request={"event_id": str(event.id), **request})  # fmt: skip
    session.add(run)
    await session.flush()
    return run


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    request = run.request or {}
    event = await session.get(EventRecord, uuid.UUID(str(request.get("event_id"))))
    if event is None:
        raise StudioError("That event was deleted before its run started.")
    if run.job_slot == DEBRIEF:
        day = date.fromisoformat(request["day"]) if request.get("day") else None
        leads = await debrief.leads_of(session, event, day)
        data = {"event_id": str(event.id), "day": request.get("day"), "transcript": request.get("transcript") or "",
                "leads": [{"lead_id": str(x.lead_id), "status": x.outcome or x.status, "rating": x.rating, "note": x.note} for x in leads]}  # fmt: skip
        return {"data": json.dumps(data, default=str)}
    traveller_id = request.get("traveller_id")
    traveller = await session.get(UserRecord, uuid.UUID(traveller_id)) if traveller_id else None
    guests = await debrief.guests_of(session, event)
    logistics, booth = await live_logistics(session, event, traveller.id if traveller else None, now)  # read now: the pack follows what the Logistics tab says today
    data = {
        "event_id": str(event.id),
        "event": {"name": event.name, "date_start": event.date_start, "date_end": event.date_end, "location": event.location, "city": getattr(event, "city", None)},
        "traveller": {"user_id": str(traveller.id) if traveller else None, "name": traveller.name if traveller else None},
        "schedule": [{"time": g.time, "person": g.person, "account": g.account_name, "host": g.host} for g in guests if g.time],
        "expected_guests": [{"person": g.person, "account": g.account_name, "host": g.host, "time": g.time, "gift": g.gift} for g in guests],
        "booth": booth, "logistics": logistics,
    }  # fmt: skip
    return {"data": json.dumps(data, default=str)}


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime | None = None, partial: bool = False) -> None:
    at = now or datetime.utcnow()
    run.status, run.ended_at, run.error = status, at, error
    request = run.request or {}
    if not output or run.ingested_at is not None or not request.get("event_id"):
        return
    event_id = uuid.UUID(str(request["event_id"]))
    count = 0
    if run.job_slot == DEBRIEF:
        mine = set((await session.scalars(select(EventLeadDetailRecord.lead_id).where(EventLeadDetailRecord.event_id == event_id))).all())
        for raw in output.get("leads") or []:
            try:
                lead_id = uuid.UUID(str(raw.get("lead_id")))
            except (ValueError, AttributeError, TypeError):
                continue
            if lead_id not in mine:
                continue
            proposed = {k: str(raw[k])[:1000] for k in ("next_step", "persona_to_pursue") if raw.get(k)}
            if raw.get("rating") in RATINGS:
                proposed["rating"] = raw["rating"]
            if raw.get("status") in STATUSES:
                proposed["status"] = raw["status"]
            if not proposed:
                continue
            session.add(EventDebriefSuggestionRecord(id=uuid.uuid4(), event_id=event_id, run_id=run.id, lead_id=lead_id, day=date.fromisoformat(request["day"]) if request.get("day") else None, proposed=proposed,
                                                     status="proposed", created_at=at))  # fmt: skip
            count += 1
    else:
        sections = [{"title": str(s["title"])[:200], "body": str(s.get("body") or "")[:8000]} for s in output.get("sections") or [] if isinstance(s, dict) and s.get("title")]
        if sections:
            traveller_id = request.get("traveller_id")
            traveller = await session.get(UserRecord, uuid.UUID(traveller_id)) if traveller_id else None
            event = await session.get(EventRecord, event_id)
            session.add(EventBriefDraftRecord(id=uuid.uuid4(), event_id=event_id, run_id=run.id, traveller_id=traveller.id if traveller else None, traveller_name=traveller.name if traveller else None,
                                              title=f"Brief pack: {event.name if event else 'event'}" + (f" for {traveller.name}" if traveller else ""), sections=sections, status="draft", created_at=at))  # fmt: skip
            count = 1
    await session.flush()
    run.ingested_at = at
    run.counts = {**(run.counts or {}), "proposed" if run.job_slot == DEBRIEF else "drafts": count, "partial": partial}
