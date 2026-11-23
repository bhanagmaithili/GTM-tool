"""The day of the event: phone capture, expected guests, debrief, brief pack (Events P5). Everything here is OFF by default and sends nothing."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, File, Request, Response, UploadFile, status
from sqlalchemy import select

from gtm.modules.events import during_agents as agents
from gtm.modules.events import during_capture as capture
from gtm.modules.events import during_csv_upload as csv_upload
from gtm.modules.events import during_debrief as debrief
from gtm.modules.events import during_ended as ended
from gtm.modules.events import during_scan_import as scan_import
from gtm.modules.events.during_csv_schemas import CsvUploadResult
from gtm.modules.events.during_models import EventBriefDraftRecord
from gtm.modules.events.during_schemas import (
    BriefDraft, BriefRun, CaptureIn, CaptureOut, ConvertOut, DebriefRun, DebriefView, DuringSettings, EndStatuses, EventLead, Guest, GuestEdit, GuestIn, LeadEdit, LeadEnd, Started, TodayEvent, TouchIn,
)  # fmt: skip
from gtm.modules.events.models import EventRecord
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform import workspace
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/events", tags=["events during"])
CAP = "work_event_leads"


def _works(actor: Actor) -> None:
    if not actor.can(CAP):
        raise Forbidden("Capturing and debriefing event leads isn't part of your role.")


@router.get("/during/today", response_model=list[TodayEvent])
async def events_today(session: DbSession, actor: CurrentActor) -> list[TodayEvent]:
    """The events on today (give or take a day for time zones), for the phone screen's default."""
    _works(actor)
    today = date.today()
    rows = (await session.scalars(select(EventRecord).where(EventRecord.date_start.is_not(None)).order_by(EventRecord.date_start))).all()
    return [TodayEvent(id=e.id, name=e.name, date_start=e.date_start, date_end=e.date_end, location=e.location) for e in rows if capture.today_window(today, e.date_start, e.date_end)]


@router.get("/during/settings", response_model=DuringSettings)
async def get_during_settings(session: DbSession, actor: CurrentActor) -> DuringSettings:
    _works(actor)
    return DuringSettings(owner_routing_on=(await capture.load_settings(session)).owner_routing_on)


@router.put("/during/settings", response_model=DuringSettings)
async def save_during_settings(body: DuringSettings, session: DbSession, actor: CurrentActor) -> DuringSettings:
    """Admins and whoever sets up sourcing: send event leads to the account's owner instead of the rotation."""
    if not (actor.is_admin or actor.can("manage_sourcing")):
        raise Forbidden("Event routing is for admins and whoever sets up events.")
    return DuringSettings(owner_routing_on=(await capture.save_settings(session, actor, owner_routing_on=body.owner_routing_on)).owner_routing_on)


@router.post("/{event_id}/leads", response_model=CaptureOut, status_code=status.HTTP_201_CREATED)
async def capture_event_lead(event_id: uuid.UUID, body: CaptureIn, session: DbSession, actor: CurrentActor) -> CaptureOut:
    """One booth conversation: person, company, hot, warm or cold, a note. Matches an existing account without creating accounts, people or deals."""
    _works(actor)
    return await capture.capture(session, actor, await capture.get_event(session, event_id), body)


@router.post("/{event_id}/scan-import", response_model=scan_import.ScanImportResult)
async def import_scan_file(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, file: UploadFile = File(...), dry_run: bool = True) -> scan_import.ScanImportResult:
    """The organiser's badge-scan file (CSV) into this event's leads. Dry run is the default: it counts new, already here, matched and not in the CRM and writes nothing."""
    _works(actor)
    event = await capture.get_event(session, event_id)
    content = await file.read(scan_import.MAX_BYTES + 1)
    if len(content) > scan_import.MAX_BYTES:
        raise Unprocessable("That file is too large (2 MB at most).")
    try:
        result = await scan_import.run(session, actor, event, content, dry_run=dry_run)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc
    await session.rollback() if dry_run else await session.commit()
    return result


@router.get("/during/csv-template", response_class=Response)
async def csv_template(actor: CurrentActor) -> Response:
    """The sample file for the booth capture CSV upload: the seven columns it reads, with two example rows."""
    _works(actor)
    return Response(csv_upload.TEMPLATE, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{csv_upload.TEMPLATE_NAME}"'})


@router.post("/{event_id}/csv-upload", response_model=CsvUploadResult)
async def upload_leads_csv(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, file: UploadFile = File(...), dry_run: bool = True) -> CsvUploadResult:
    """A CSV from the team's scanning tool into this event's leads. Dry run is the default and writes nothing. The import skips people already event leads, never creates one twice,
    and gives an existing account or contact the event's name as a tag. Nothing is sent."""
    _works(actor)
    event = await capture.get_event(session, event_id)
    content = await file.read(csv_upload.MAX_BYTES + 1)
    if len(content) > csv_upload.MAX_BYTES:
        raise Unprocessable(f"That file is too large ({csv_upload.MAX_BYTES // (1024 * 1024)} MB at most).")
    try:
        result = await csv_upload.run(session, actor, event, content, dry_run=dry_run, filename=file.filename)
    except ValueError as exc:
        raise Unprocessable(str(exc)) from exc
    if dry_run:
        await session.rollback()
    return result


@router.get("/{event_id}/leads", response_model=list[EventLead])
async def event_leads(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, day: date | None = None) -> list[EventLead]:
    _works(actor)
    return await debrief.leads_of(session, await capture.get_event(session, event_id), day)


@router.get("/{event_id}/captured-leads", response_model=list[EventLead])
async def captured_leads(event_id: uuid.UUID, request: Request, session: DbSession, _actor: CurrentActor, show: Literal["open", "ended", "all"] = "all") -> list[EventLead]:
    """The event page's Leads tab: every lead captured at this event, read-only. Open to signed-in people like the other event reads; never to the Partnerships workspace."""
    if (request.headers.get(workspace.HEADER) or "").strip().lower() == "partner":
        raise Forbidden("Event leads belong to the Sales workspace.")
    workspace.scope(session, "sales")
    return await debrief.leads_of(session, await capture.get_event(session, event_id), show=show)


@router.get("/during/end-statuses", response_model=EndStatuses)
async def lead_end_statuses(session: DbSession, actor: CurrentActor) -> EndStatuses:
    """The words an event lead can end with (admins edit the list in the events settings)."""
    _works(actor)
    return EndStatuses(statuses=await ended.statuses(session))


@router.put("/{event_id}/leads/{lead_id}/end-status", response_model=EventLead)
async def set_lead_end_status(event_id: uuid.UUID, lead_id: uuid.UUID, body: LeadEnd, session: DbSession, actor: CurrentActor) -> EventLead:
    """End a lead (not interested, no response, closed) or reopen it (empty). Written to the lead's history. Nothing is sent."""
    _works(actor)
    event = await capture.get_event(session, event_id)
    await ended.set_end_status(session, actor, event, lead_id, body.end_status)
    return next(lead for lead in await debrief.leads_of(session, event, show="all") if lead.lead_id == lead_id)


@router.post("/{event_id}/leads/{lead_id}/convert", response_model=ConvertOut)
async def convert_lead_to_deal(event_id: uuid.UUID, lead_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ConvertOut:
    """Make the lead's account a deal (or use its open one), link it and end the lead as "converted to deal". Twice returns the same deal. 422 with the reason when it can't. Nothing is sent."""
    _works(actor)
    return await ended.convert_to_deal(session, actor, await capture.get_event(session, event_id), lead_id)


@router.post("/{event_id}/leads/{lead_id}/touches", status_code=204)
async def log_event_touch(event_id: uuid.UUID, lead_id: uuid.UUID, body: TouchIn, session: DbSession, actor: CurrentActor) -> Response:
    """A dinner, lunch or coffee invite, logged on the event lead. Nothing is sent."""
    _works(actor)
    await capture.touch(session, actor, await capture.get_event(session, event_id), lead_id, body)
    return Response(status_code=204)


@router.get("/{event_id}/guests", response_model=list[Guest])
async def expected_guests(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, day: date | None = None) -> list[Guest]:
    """Today's expected guests for the booth captain: who, host, time and gift."""
    _works(actor)
    return await debrief.guests_of(session, await capture.get_event(session, event_id), day)


@router.post("/{event_id}/guests", response_model=Guest, status_code=201)
async def add_expected_guest(event_id: uuid.UUID, body: GuestIn, session: DbSession, actor: CurrentActor) -> Guest:
    _works(actor)
    event = await capture.get_event(session, event_id)
    new = await debrief.add_guest(session, event, body)
    return next(g for g in await debrief.guests_of(session, event) if g.id == new)


@router.patch("/{event_id}/guests/{guest_id}", response_model=Guest)
async def edit_expected_guest(event_id: uuid.UUID, guest_id: uuid.UUID, body: GuestEdit, session: DbSession, actor: CurrentActor) -> Guest:
    _works(actor)
    event = await capture.get_event(session, event_id)
    await debrief.edit_guest(session, event, guest_id, body)
    return next(g for g in await debrief.guests_of(session, event) if g.id == guest_id)


@router.get("/{event_id}/debrief", response_model=DebriefView)
async def get_debrief(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, day: date | None = None) -> DebriefView:
    """The day's event leads in one place, with what the debrief agent proposes (when it is on)."""
    _works(actor)
    return await debrief.debrief(session, await capture.get_event(session, event_id), day, await agents.usable_slot(session, agents.DEBRIEF) is not None)


@router.put("/{event_id}/debrief/leads/{lead_id}", response_model=DebriefView)
async def edit_debrief_lead(event_id: uuid.UUID, lead_id: uuid.UUID, body: LeadEdit, session: DbSession, actor: CurrentActor, day: date | None = None) -> DebriefView:
    """Set a lead's rating, status, next step and due date. Each change is written to the lead's history."""
    _works(actor)
    event = await capture.get_event(session, event_id)
    await debrief.edit_lead(session, actor, event, lead_id, body)
    return await debrief.debrief(session, event, day, await agents.usable_slot(session, agents.DEBRIEF) is not None)


@router.post("/{event_id}/debrief/run", response_model=Started, status_code=202)
async def run_debrief_agent(event_id: uuid.UUID, body: DebriefRun, session: DbSession, actor: CurrentActor) -> Started:
    """Ask the debrief agent to propose updates. 409 while its slot is off. It only proposes: a person applies each one."""
    _works(actor)
    event = await capture.get_event(session, event_id)
    run = await agents.queue(session, agents.DEBRIEF, event, {"day": body.day.isoformat() if body.day else None, "transcript": body.transcript or ""}, utc_now_naive(), started_by=actor.user_id)
    await session.commit()
    return Started(run_id=run.id)


@router.post("/{event_id}/debrief/suggestions/{suggestion_id}/{verb}", response_model=DebriefView)
async def decide_debrief_suggestion(event_id: uuid.UUID, suggestion_id: uuid.UUID, verb: str, session: DbSession, actor: CurrentActor, day: date | None = None) -> DebriefView:
    """Apply or dismiss one proposed update (verb: apply | dismiss)."""
    _works(actor)
    from gtm.platform.errors import Unprocessable

    if verb not in ("apply", "dismiss"):
        raise Unprocessable("Use apply or dismiss.")
    event = await capture.get_event(session, event_id)
    await debrief.decide_suggestion(session, actor, event, suggestion_id, apply=verb == "apply")
    return await debrief.debrief(session, event, day, await agents.usable_slot(session, agents.DEBRIEF) is not None)


@router.post("/{event_id}/brief-pack/run", response_model=Started, status_code=202)
async def run_brief_pack(event_id: uuid.UUID, body: BriefRun, session: DbSession, actor: CurrentActor) -> Started:
    """Ask the brief agent for a traveller's brief. It is stored as a draft; nothing is sent."""
    _works(actor)
    event = await capture.get_event(session, event_id)
    run = await agents.queue(session, agents.BRIEF_PACK, event, {"traveller_id": str(body.traveller_id) if body.traveller_id else None}, utc_now_naive(), started_by=actor.user_id)
    await session.commit()
    return Started(run_id=run.id)


@router.get("/{event_id}/brief-pack", response_model=list[BriefDraft])
async def brief_pack_drafts(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[BriefDraft]:
    _works(actor)
    await capture.get_event(session, event_id)
    rows = (await session.scalars(select(EventBriefDraftRecord).where(EventBriefDraftRecord.event_id == event_id).order_by(EventBriefDraftRecord.created_at.desc()))).all()
    return [BriefDraft(id=r.id, traveller_name=r.traveller_name, title=r.title, sections=r.sections or [], status=r.status, created_at=r.created_at) for r in rows]
