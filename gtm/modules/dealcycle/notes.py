"""After every meeting (spec 33.3, 33.6): find the notes, or ask for them. Checked every 30 minutes for 24 hours after it ends."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, Text, and_, column, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import GoogleError, Workspace, file_id_of
from gtm.modules.dealcycle import ladder, replies, stages, store, tell
from gtm.modules.dealcycle.models import MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import (
    BELL_NOTES, ENDED, FIRST_MEETING_STAGES, FOUND, ITEM_NOTES, MAX_NOTES_CHARS, MIN_NOTES_CHARS, MISSING, MISSING_AFTER_HOURS, NO_SHOW, NOTES_CHECK_MINUTES, NOTES_STORE_CHARS, NOTES_WINDOW_HOURS, PASTED, WAITING,
)  # fmt: skip
from gtm.modules.deals.models import DealRecord
from gtm.modules.meetings import attendance, recordings
from gtm.modules.meetings import repo as meetings_repo
from gtm.modules.meetings.notetaker import names_another, notes_table
from gtm.modules.meetings.recordings import notes as recording_notes
from gtm.modules.meetings.repo import meetings
from gtm.modules.meetings.work import hidden_ids, hold_ids
from gtm.platform.auth import Actor
from gtm.platform import workspace
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

logger = logging.getLogger(__name__)
_s = MeetingStateRecord
_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("content", Text), column("ai_summary", Text),
    column("external_source", String), column("external_source_id", String), column("created_at"), column("metadata", JSONB),
)  # fmt: skip
# Whose deal a meeting's state is: each workspace's pass looks only at the meetings on its own deals, so a Sales pass never closes off a partner meeting.
_deals = workspace.table("deals", column("id", UUID(as_uuid=True)))
SUMMARY_CHARS = 900
NOTES_READ_PER_MEETING = 2
BATCH = 50
_RESCHEDULED = "rescheduled"


async def _read_doc(google: Workspace, user_id: Any, url: str | None) -> str | None:
    file_id = file_id_of(url)
    if file_id is None or user_id is None:
        return None
    try:
        return (await google.export_text(user_id, file_id)).strip() or None
    except GoogleError as error:
        logger.info("A notes doc couldn't be read: %s", error)
        return None


async def _typed(session: AsyncSession, state: MeetingStateRecord, now: datetime) -> str | None:
    """The meeting page's Notes box. Notes once taken stay, so a transcript gets until the rep would be asked for one. Anything saved before the meeting began was prep, and on a meeting logged as rescheduled it's about the move."""
    if now - state.ends_at < timedelta(hours=MISSING_AFTER_HOURS):
        return None
    row = (await session.execute(select(meetings.c.raw_notes, meetings.c.updated_at, meetings.c.status).where(meetings.c.id == state.meeting_id))).first()
    typed = (row.raw_notes or "").strip() if row is not None else ""
    if len(typed) < MIN_NOTES_CHARS or row.status == _RESCHEDULED or (row.updated_at is not None and row.updated_at < state.scheduled_at):
        return None
    return typed


async def _find(session: AsyncSession, google: Workspace, state: MeetingStateRecord, now: datetime) -> tuple[str, str, str | None] | None:
    """(text, source, link): Gemini's or a notetaker's email, the doc it points at, tl;dv's copy of the call, then what the rep typed on the meeting page. An email from before this time began is about an earlier one, like a notetaker's from a no-show whose invite then moved."""
    n = notes_table.c
    title = await session.scalar(select(meetings.c.title).where(meetings.c.id == state.meeting_id))
    written = (await session.execute(select(n.provider, n.text, n.doc_url, n.user_id, n.subject, n.matched_by).where(n.meeting_id == state.meeting_id, n.received_at >= state.scheduled_at).order_by(n.received_at.desc()))).all()
    for provider, text, doc_url, user_id, subject, matched_by in written:
        if names_another(subject, matched_by, title):
            continue
        full = await _read_doc(google, user_id, doc_url) if doc_url else None
        body = full or (text or "").strip()
        if body:
            return body[:NOTES_STORE_CHARS], provider or "notes", doc_url
    m = meetings.c
    window = timedelta(minutes=90)
    twin = (await session.execute(
        select(m.raw_notes, m.ai_summary, m.research_data, m.recording_url).where(m.deal_id == state.deal_id, m.external_source == "tldv", m.scheduled_at >= state.scheduled_at - window, m.scheduled_at <= state.scheduled_at + window).limit(1)
    )).first()  # fmt: skip
    if twin is not None:
        recording = twin.research_data.get("tldv") if isinstance(twin.research_data, dict) else None
        body = recording_notes(recording) if isinstance(recording, dict) else None
        body = body or (twin.raw_notes or twin.ai_summary or "").strip()
        if body:
            return body[:NOTES_STORE_CHARS], "tldv", twin.recording_url
    typed = await _typed(session, state, now)
    return (typed[:NOTES_STORE_CHARS], "typed", None) if typed else None


async def _who_joined(session: AsyncSession, state: MeetingStateRecord) -> attendance.Verdict:
    row = (await session.execute(meetings_repo.base_query().where(meetings.c.id == state.meeting_id))).first()
    if row is None:
        return attendance.Verdict(attendance.UNKNOWN)
    internal = await meetings_repo.internal_domains(session)
    return await attendance.for_meeting(session, row, await recordings.twin_of(session, row, internal), internal, reads=attendance.Reads(NOTES_READ_PER_MEETING))


async def take(session: AsyncSession, state: MeetingStateRecord, deal: DealRecord, text: str, source: str, url: str | None, now: datetime) -> None:
    """The notes are in: on the deal, new people added, the first move made, and the next-step pack asked for."""
    state.notes_state, state.notes_source, state.notes_text, state.notes_url, state.notes_found_at = (PASTED if source in ("pasted", "voice", "typed") else FOUND), source, text, url, now
    await session.execute(_activities.insert().values(
        id=uuid.uuid4(), deal_id=deal.id, type="transcript", source="deal_cycle", content=text[:MAX_NOTES_CHARS],  # the activity (timeline, research and deal-cycle readers, some sent to a model) keeps the former 40,000
        ai_summary=text[:SUMMARY_CHARS], external_source="deal_cycle", external_source_id=f"notes:{state.meeting_id}", created_at=now, metadata={"provider": source, "meeting_id": str(state.meeting_id)},
    ))  # fmt: skip
    deal.last_activity_at = now
    row = (await session.execute(select(meetings.c.attendees).where(meetings.c.id == state.meeting_id))).first()
    known = {email.lower() for email in (await session.scalars(select(UserRecord.email))).all()}
    outside = [item for item in (row.attendees if row is not None and isinstance(row.attendees, list) else []) if isinstance(item, dict) and str(item.get("email") or "").lower() not in known]
    await replies.add_attendees(session, deal, outside, now)
    if state.is_first and deal.stage in FIRST_MEETING_STAGES:
        await stages.held(session, deal, text[:SUMMARY_CHARS], now)
    await ladder.resolve(session, ITEM_NOTES, str(state.meeting_id), now)
    if await store.queue_run(session, deal, ENDED, now, meeting_id=state.meeting_id) is not None:
        state.ended_run_at = now


async def _mark_no_show(session: AsyncSession, state: MeetingStateRecord, deal: DealRecord, now: datetime) -> None:
    """It didn't happen: the no-show draft, with new slots (spec 33.2)."""
    state.notes_state = NO_SHOW
    await ladder.resolve(session, ITEM_NOTES, str(state.meeting_id), now)
    row = await store.state_of(session, deal.id)
    row.pending_calendar = [*(row.pending_calendar or []), {"kind": "no_show", "meeting_id": str(state.meeting_id)}]


async def check(session: AsyncSession, google: Workspace, now: datetime) -> dict[str, int]:
    since = now - timedelta(hours=NOTES_WINDOW_HOURS)
    last_look = now - timedelta(minutes=NOTES_CHECK_MINUTES)
    # The ladder keeps asking about missing notes after the day of looking, so what the rep then records on the meeting page still counts.
    recorded = select(meetings.c.id).where(or_(meetings.c.status.in_(("cancelled", NO_SHOW, _RESCHEDULED, "completed")), meetings.c.raw_notes.is_not(None)))
    query = select(_s).where(_s.notes_state.in_((WAITING, MISSING)), _s.deal_id.in_(select(_deals.c.id)), _s.meeting_id.not_in(hidden_ids()), _s.ends_at <= now, or_(_s.ends_at >= since, and_(_s.notes_state == MISSING, _s.meeting_id.in_(recorded))), (_s.notes_checked_at.is_(None)) | (_s.notes_checked_at <= last_look)).order_by(_s.ends_at).limit(BATCH)
    found = told = no_shows = 0
    for state in (await session.scalars(query)).all():
        state.notes_checked_at = now
        deal = await session.get(DealRecord, state.deal_id)
        status = await session.scalar(select(meetings.c.status).where(meetings.c.id == state.meeting_id))
        if deal is None or deal.deleted_at is not None or status == "cancelled":
            state.notes_state = "skipped"
            continue
        if status == NO_SHOW:
            await _mark_no_show(session, state, deal, now)
            no_shows += 1
            await session.commit()
            continue
        notes = await _find(session, google, state, now)
        doubt = None
        # A transcript alone doesn't make it held: we can talk with nobody else there. What a rep typed, or logging it held, is their word for it.
        if notes is not None and notes[1] != "typed" and status != "completed" and state.scheduled_at >= await meetings_repo.judged_from(session):
            verdict = await _who_joined(session, state)
            if verdict.joined != attendance.YES:
                notes, doubt = None, verdict
        if notes is not None:
            await take(session, state, deal, notes[0], notes[1], notes[2], now)
            found += 1
        elif status == _RESCHEDULED or await session.scalar(select(meetings.c.id).where(meetings.c.id == state.meeting_id, meetings.c.id.in_(hold_ids()))):
            # Nobody's asked about a time the rep says moved, or a slot that was only held. It stays waiting, so a transcript still counts and keep_in_step follows the invite if it moves.
            if state.notes_state == MISSING:
                state.notes_state, state.missing_told_at = WAITING, None
                await ladder.resolve(session, ITEM_NOTES, str(state.meeting_id), now)
        elif now - state.ends_at >= timedelta(hours=MISSING_AFTER_HOURS) and state.missing_told_at is None:
            state.notes_state, state.missing_told_at = MISSING, now
            title = await session.scalar(select(meetings.c.title).where(meetings.c.id == state.meeting_id))
            await tell.nudge(
                session, deal.assigned_to_id, BELL_NOTES, f"Did {title or deal.name} happen?" if doubt else f"No transcript found for {title or deal.name}", f"{doubt.why or 'The notes do not show anyone from their side joining.'} Log what happened on the meeting page, or add your own notes." if doubt else "Paste the transcript (Granola, Teams, Zoom) or tell us in a few lines (typed or voice) what happened and what's next.", deal, now, dedupe=f"notes-missing:{state.meeting_id}:{state.ends_at:%Y%m%d%H%M}",
            )  # fmt: skip
            told += 1
        await session.commit()
    return {"notes_found": found, "notes_asked": told, "no_shows": no_shows}


async def _state_for(session: AsyncSession, actor: Actor, meeting_id: uuid.UUID) -> tuple[MeetingStateRecord, DealRecord]:
    state = await session.get(_s, meeting_id)
    deal = await session.get(DealRecord, state.deal_id) if state is not None else None
    if state is None or deal is None:
        raise NotFound("That meeting isn't on a deal.")
    if actor.user_id not in (deal.assigned_to_id, deal.sdr_id) and not actor.is_admin:
        raise Forbidden("Only the deal's AE or SDR can add these.")
    return state, deal


async def paste(session: AsyncSession, actor: Actor, meeting_id: uuid.UUID, text: str, now: datetime) -> None:
    """Pasted or typed, it's handled like a transcript (spec 33.6)."""
    state, deal = await _state_for(session, actor, meeting_id)
    cleaned = text.strip()
    if len(cleaned) < MIN_NOTES_CHARS:
        raise Unprocessable("Say a little more about what happened and what's next.")
    if state.notes_state in (FOUND, PASTED):
        raise Conflict("This meeting already has notes.")
    await take(session, state, deal, cleaned[:NOTES_STORE_CHARS], "pasted", None, now)


async def dictated(session: AsyncSession, actor: Actor, meeting_id: uuid.UUID, audio_id: uuid.UUID) -> None:
    """A spoken account: the worker writes it out, and then it's the same as pasting."""
    state, _ = await _state_for(session, actor, meeting_id)
    state.pending_audio_id = audio_id


async def audio_waiting(session: AsyncSession) -> list[uuid.UUID]:
    return list((await session.scalars(select(_s.pending_audio_id).where(_s.pending_audio_id.is_not(None)))).all())


async def finish_transcript(session: AsyncSession, audio_id: uuid.UUID, text: str | None, now: datetime) -> int:
    rows = (await session.scalars(select(_s).where(_s.pending_audio_id == audio_id))).all()
    for state in rows:
        state.pending_audio_id = None
        deal = await session.get(DealRecord, state.deal_id)
        said = (text or "").strip()
        if deal is not None and said:
            await take(session, state, deal, said[:NOTES_STORE_CHARS], "voice", None, now)
        elif deal is not None:
            await tell.nudge(session, deal.assigned_to_id, BELL_NOTES, f"Your recording for {deal.name} couldn't be written out", "Type what happened instead.", deal, now, dedupe=f"voice-failed:{audio_id}")
    await session.commit()
    return len(rows)


async def no_show(session: AsyncSession, actor: Actor, meeting_id: uuid.UUID, now: datetime) -> None:
    """The AE says it didn't happen. Logging it on the meeting page gets here by way of check too, so saying it twice still asks once."""
    state, deal = await _state_for(session, actor, meeting_id)
    if state.notes_state in (FOUND, PASTED):
        raise Conflict("This meeting has notes, so it happened.")
    if state.notes_state != NO_SHOW:
        await _mark_no_show(session, state, deal, now)
