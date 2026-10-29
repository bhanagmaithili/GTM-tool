"""Calls: the call screen's options, a prospect's or deal's call history with recordings, and the pre-call brief.

Logging a call still writes through the classic endpoints (PUT /contacts,
POST /activities, POST /calls/recordings), which run the disposition rules:
sequence status, stopping outreach, deal suggestions and account status.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Query

from gtm.modules.calls import brief, repo
from gtm.modules.calls.schemas import CallBrief, CallLog, CallOptions, Recording
from gtm.modules.calls.vocabulary import ENTITY, TOUCH
from gtm.modules.research import budget, runs
from gtm.modules.research import notes as prep_notes
from gtm.modules.research import call as call_prep
from gtm.modules.research import views as research_views
from gtm.modules.research.schemas import CallPrepView, PrepContext, PrepNotesIn, ResearchRun
from gtm.modules.prospects.vocabulary import ENTITY as PROSPECT
from gtm.platform import picklists
from gtm.platform.auth import CurrentActor
from gtm.platform.db import BackgroundSessions, DbSession
from gtm.platform.errors import BadRequest, NotFound

router = APIRouter(prefix="/calls", tags=["calls"])


@router.get("/options", response_model=CallOptions)
async def get_call_options(session: DbSession, _actor: CurrentActor) -> CallOptions:
    return CallOptions(
        outcomes=await picklists.options(session, ENTITY, "outcome"),
        dispositions=await picklists.options(session, PROSPECT, "call_disposition"),
        note_chips=await picklists.options(session, ENTITY, "note_chip"),
        next_steps=await picklists.options(session, ENTITY, "next_step"),
        linkedin_outcomes=await picklists.options(session, PROSPECT, "linkedin_status"),
        email_outcomes=await picklists.options(session, TOUCH, "email_outcome"),
        whatsapp_outcomes=await picklists.options(session, TOUCH, "whatsapp_outcome"),
    )


@router.get("", response_model=CallLog)
async def list_calls(
    session: DbSession,
    actor: CurrentActor,
    prospect_id: uuid.UUID | None = None,
    deal_id: uuid.UUID | None = Query(None, description="A deal's calls include those logged on its stakeholders."),
    limit: int = Query(30, ge=1, le=repo.CALL_LIMIT),
) -> CallLog:
    """Logged calls newest first, each with its recording, plus recordings no call points to."""
    if (prospect_id is None) == (deal_id is None):
        raise BadRequest("Ask for one prospect's or one deal's calls.")
    return await repo.call_log(session, prospect_id=prospect_id, deal_id=deal_id, me=actor.user_id, is_admin=actor.is_admin, limit=limit)


@router.get("/recordings/{recording_id}", response_model=Recording)
async def get_call_recording(recording_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Recording:
    """Poll this while the recording is transcribed and classified."""
    return await repo.get_recording(session, recording_id, actor.user_id, actor.is_admin)


@router.get("/brief/{prospect_id}", response_model=CallBrief)
async def get_call_brief(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> CallBrief:
    return await brief.build(session, prospect_id)


@router.get("/prep/{prospect_id}", response_model=CallPrepView)
async def get_call_prep(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> CallPrepView:
    """The researched prep for calling this person: a glance line, opener, problem, questions, likely objections, the ask, and
    for a follow-up where the last conversation left off; every fact numbered to its source."""
    return await research_views.call(session, prospect_id)


@router.get("/prep/{prospect_id}/context", response_model=PrepContext)
async def get_call_prep_context(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PrepContext:
    """What our prep would read about this person (their record, the account's research, every call, email and meeting with
    them, Beacon's knowledge), written as a prompt to take to your own AI. No AI runs here; copying it costs nothing."""
    text = await call_prep.copy_context(session, prospect_id, actor)
    if text is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    return PrepContext(text=text)


@router.put("/prep/{prospect_id}/notes", response_model=CallPrepView)
async def save_call_prep_notes(prospect_id: uuid.UUID, body: PrepNotesIn, session: DbSession, actor: CurrentActor) -> CallPrepView:
    """Keep your own prep notes for calling this person, pasted from wherever you gathered them. Saving again replaces them;
    the team sees who added them and when."""
    view = await research_views.call(session, prospect_id)  # 404 for a deleted prospect
    await prep_notes.save(session, "call", actor, body.text, prospect_id=prospect_id)
    return view.model_copy(update={"notes": await prep_notes.latest(session, "call", prospect_id=prospect_id)})


@router.delete("/prep/{prospect_id}/notes", response_model=CallPrepView)
async def remove_call_prep_notes(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> CallPrepView:
    """Take the pasted prep notes off this person (they stay on record, hidden)."""
    await research_views.call(session, prospect_id)
    await prep_notes.remove(session, "call", prospect_id=prospect_id)
    return await research_views.call(session, prospect_id)


@router.post("/prep/{prospect_id}", response_model=ResearchRun, status_code=202)
async def start_call_prep(
    prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor, background: BackgroundTasks, sessions: BackgroundSessions
) -> ResearchRun:
    """Prepare the call (about a minute). A prep that still holds, or one under way, comes back instead of a new one."""
    view = await research_views.call(session, prospect_id)
    if view.run and (view.run.status == "running" or (view.fresh and view.run.status == "ready")):
        return view.run
    await budget.check(session, actor)
    brief, new = await runs.start(session, "call", actor.user_id, prospect_id=prospect_id)
    if new:
        background.add_task(call_prep.prepare, sessions, brief.id, prospect_id, actor)
    return await research_views.run_view(session, brief)
