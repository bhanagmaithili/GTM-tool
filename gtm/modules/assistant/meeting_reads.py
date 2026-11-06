"""Zippy's tools for meetings: find one by company, person, deal or date, then read it (spec 39.4, 39.5).

The Meetings page's list leaves out what isn't a rep's work, which is right for a list and wrong for a name: someone
asking about a customer's call means that call. So a named search looks everywhere, says what kind of meeting it found,
and only a plain list of someone's meetings follows the page. tl;dv keeps its own row for a call the calendar has, and
each call comes back once, knowing what either row holds.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import Text, and_, cast, false, func, or_, select

from gtm.modules.assistant import lookup
from gtm.modules.assistant.toolkit import Tool, ToolContext, Verbatim
from gtm.modules.dealcycle.models import CommitmentRecord, MeetingStateRecord
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import api as meetings_api
from gtm.modules.meetings import notetaker, recordings, repo, work
from gtm.modules.meetings.vocabulary import OUTCOMES
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive

m = repo.meetings
HELD = tuple(option.value for option in OUTCOMES if (option.flags or {}).get("held"))
DID_NOT_HAPPEN = ("cancelled", "rescheduled")
WIDER = 3  # rows read per row asked for, as a call's two rows come back as one
NOTES_CHARS = 5000
TRANSCRIPT_CHARS = 12000
BRIEF_CHARS = 2500
AROUND = 2  # lines kept either side of a part of a transcript that matches
EARLIER = 4


def _filled(column: Any) -> Any:
    return func.coalesce(func.length(func.trim(column)), 0) > 0


def _has_notes() -> Any:
    n = notetaker.notes_table
    return or_(_filled(m.c.raw_notes), _filled(m.c.ai_summary), _filled(m.c.mom_draft), select(n.c.id).where(n.c.meeting_id == m.c.id).exists())


def _has_transcript() -> Any:
    return func.coalesce(func.jsonb_typeof(m.c.research_data["tldv"]["transcript"]).in_(("object", "array")), false())


def _has_recording() -> Any:
    return or_(m.c.external_source == "tldv", _filled(m.c.recording_url))


def _held() -> Any:
    """Logged as held, or nothing logged and something to show it happened."""
    return or_(m.c.status.in_(HELD), and_(repo.is_open(), or_(_has_notes(), _has_recording())))


def _people(term: str) -> Any:
    words = term.split() or [term]
    return and_(*(cast(m.c.attendees, Text).icontains(word, autoescape=True) for word in words))


class FindMeetingsParams(BaseModel):
    company: str | None = Field(None, description="A company or account: its name, an old name or a domain.")
    person: str | None = Field(None, description="Someone on the invite: a name or an email.")
    deal: str | None = Field(None, description="A deal's name.")
    when: Literal["last", "next", "range"] = Field("last", description="last: newest first, up to now. next: soonest first, from now. range: between since and until, newest first.")
    since: date | None = Field(None, description="With range: the first day, in the person's time zone.")
    until: date | None = Field(None, description="With range: the last day, in the person's time zone.")
    held_only: bool = Field(False, description="Only meetings that took place. Use for what was said or decided, not for what's on the calendar.")
    mine: bool = Field(False, description="Only the person's own: on their calendar, or on their deals and accounts.")
    limit: int = Field(10, ge=1, le=40)


def _asked(p: FindMeetingsParams) -> str:
    named = " ".join(name for name in (p.company, p.person, p.deal) if name)
    return f"Looked for meetings with “{named}”" if named else "Looked at the meetings"


async def _who(ctx: ToolContext, p: FindMeetingsParams) -> list[Any]:
    """What the question names. Each name also reaches the title, for the invites nobody linked."""
    filters: list[Any] = []
    if p.company:
        ids, domains = await lookup.companies_named(ctx.session, p.company)
        filters.append(or_(
            m.c.company_id.in_(ids), lookup.matches(m.c.title, p.company), lookup.matches(repo.deals.c.name, p.company),
            # Someone from that company on an invite nobody linked. One linked to another account is that account's meeting.
            and_(m.c.company_id.is_(None), or_(*(cast(m.c.attendees, Text).icontains(f"@{domain}", autoescape=True) for domain in domains), false())),
        ))  # fmt: skip
    if p.person:
        filters.append(or_(_people(p.person), lookup.matches(m.c.title, p.person)))
    if p.deal:
        filters.append(or_(lookup.matches(repo.deals.c.name, p.deal), lookup.matches(m.c.title, p.deal)))
    return filters


def _when(ctx: ToolContext, p: FindMeetingsParams) -> tuple[list[Any], Any]:
    now = utc_now_naive()
    if p.when == "next":
        return [repo.is_open(), m.c.scheduled_at >= now - repo.IN_PROGRESS], m.c.scheduled_at.asc().nulls_last()
    newest = m.c.scheduled_at.desc().nulls_last()
    if p.when == "last":
        return [m.c.scheduled_at <= now, func.coalesce(m.c.status, "scheduled").not_in(DID_NOT_HAPPEN)], newest
    span = [m.c.scheduled_at >= lookup.day_start(p.since, ctx.tz)] if p.since else []
    if p.until:
        span.append(m.c.scheduled_at < lookup.day_start(p.until + timedelta(days=1), ctx.tz))
    return span, newest


async def _search(ctx: ToolContext, p: FindMeetingsParams, mine: bool) -> list[Any]:
    named = await _who(ctx, p)
    timing, order = _when(ctx, p)
    # Only the meetings the asker is in (gtm.modules.mailboxes.privacy).
    # Each workspace's own meetings, as the Meetings page lists them (46.8).
    filters = [*named, *timing, workspace.mine(m.c.workspace, ctx.session), privacy.meetings_seen(m, await privacy.viewer(ctx.session, ctx.actor.user_id))]
    if mine:
        filters.append(repo.mine(ctx.actor.user_id))
    if p.held_only:
        filters.append(_held())
    if p.company or p.deal or not named:
        filters.append(m.c.is_internal.is_not(True))
    if not named:
        filters.append(or_(m.c.id.not_in(work.hidden_ids()), m.c.id.in_(work.to_link_ids())))
    query = repo.base_query().add_columns(_has_notes().label("has_notes"), _has_transcript().label("has_transcript"), _has_recording().label("has_recording_now"))
    return (await ctx.session.execute(query.where(*filters).order_by(order, m.c.id).limit(p.limit * WIDER))).all()


def _row(ctx: ToolContext, item: Any, notes: bool, transcript: bool, recording: bool, past: bool) -> dict[str, Any]:
    named = [a.name or a.email for a in item.attendees_preview]
    return {
        "id": item.id, "title": item.title, "url": ctx.ref("meeting", item.id, item.title), "at": lookup.local_time(item.scheduled_at, ctx.tz),
        "status": "no outcome logged" if past and item.status == "scheduled" else item.status,
        "account": item.account.name if item.account else None, "deal": {"name": item.deal.name, "url": ctx.ref("deal", item.deal.id, item.deal.name)} if item.deal else None,
        "rep": item.rep.name if item.rep else None, "their_side": named, "others_on_their_side": max(item.external_count - len(named), 0) or None,
        "has_notes": notes, "has_transcript": transcript, "has_recording": recording, "not_a_sales_meeting": item.hidden.kind if item.hidden else None,
    }  # fmt: skip


async def _rows(ctx: ToolContext, p: FindMeetingsParams, found: list[Any]) -> list[dict[str, Any]]:
    """Each call once: the calendar's row when there are two, with what its recording holds."""
    internal = await repo.internal_domains(ctx.session)
    paired = recordings.pair(found, internal)
    by_id = {row.id: row for row in found}
    now = utc_now_naive()
    kept = [row for row in found if not (recordings.is_recording(row) and row.id in paired)][: p.limit]
    items = {item.id: item for item in await repo.to_items(ctx.session, kept)}
    out = []
    for row in kept:
        # A recording tl;dv couldn't link to the account isn't among what the name found.
        twin = by_id.get(paired.get(row.id)) or (await recordings.twin_of(ctx.session, row, internal) if not row.has_recording_now else None)
        recording = recordings.recording_of(twin) if twin is not None else None
        out.append(_row(ctx, items[row.id], bool(row.has_notes or (recording or {}).get("notes")), bool(row.has_transcript or (recording or {}).get("transcript")), bool(row.has_recording_now or twin is not None), row.scheduled_at is not None and row.scheduled_at < now))
    # Someone from Beacon only, found through the company's name, isn't a meeting with that company.
    return [row for row in out if not ((p.company or p.deal) and row["not_a_sales_meeting"] == "internal")]


async def find_meetings(ctx: ToolContext, p: FindMeetingsParams) -> dict[str, Any]:
    found = await _search(ctx, p, p.mine)
    note = None
    if not found and p.mine and (p.company or p.person or p.deal):
        found = await _search(ctx, p, False)
        note = "None on their own calendar, deals or accounts. These are the team's." if found else None
    meetings = await _rows(ctx, p, found)
    if not meetings:
        return {"count": 0, "note": f"No meetings matched. Searched {'their own' if p.mine else 'the whole team'} meetings by the title, account, deal and invite."}
    return {"count": len(meetings), "more_exist": len(found) >= p.limit * WIDER or None, "note": note, "meetings": meetings}


class MeetingParams(BaseModel):
    meeting_id: uuid.UUID
    include_transcript: bool = Field(False, description="Add the recording's transcript. Use when there are no notes, or the question needs exact words.")
    about: str | None = Field(None, max_length=200, description="What the question is about. A long transcript then comes back as the parts that match, not the whole text.")


def _clip(text: str | None, size: int) -> Verbatim | None:
    text = (text or "").strip()
    return Verbatim(text if len(text) <= size else text[:size].rstrip() + "…") if text else None


def transcript_lines(transcript: Any) -> list[str]:
    segments = transcript.get("data") if isinstance(transcript, dict) else None
    if not isinstance(segments, list):
        return [line for line in str(transcript or "").splitlines() if line.strip()]
    return [f"{segment.get('speaker') or 'Someone'}: {' '.join(str(segment['text']).split())}" for segment in segments if isinstance(segment, dict) and str(segment.get("text") or "").strip()]


def transcript_parts(lines: list[str], about: str | None, size: int = TRANSCRIPT_CHARS) -> dict[str, Any]:
    """All of it when it's short. When it's long, the parts with the most of the question's words, in the order they were said."""
    whole = "\n".join(lines)
    if len(whole) <= size:
        return {"text": Verbatim(whole)}
    words = set(re.findall(r"[a-z0-9]{4,}", (about or "").lower()))
    scored = {index: sum(word in line.lower() for word in words) for index, line in enumerate(lines)} if words else {}
    hits = sorted((index for index, score in scored.items() if score), key=lambda index: (-scored[index], index))
    kept: set[int] = set()
    length = 0
    for hit in hits:
        for index in range(max(hit - AROUND, 0), min(hit + AROUND + 1, len(lines))):
            if index not in kept and length + len(lines[index]) <= size:
                kept.add(index)
                length += len(lines[index]) + 1
        if length >= size:
            break
    if not kept:
        return {"text": _clip(whole, size), "cut": "Only the start of a long transcript. Ask with about to get the parts on a topic."}
    parts: list[str] = []
    for index in sorted(kept):
        if parts and index - 1 not in kept:
            parts.append("…")
        parts.append(lines[index])
    return {"text": Verbatim("\n".join(parts)), "cut": f"The parts of a long transcript that match “{about}”."}


async def _extras(ctx: ToolContext, ids: list[uuid.UUID]) -> dict[str, Any]:
    """What the deal cycle holds on this call: the commitments it took from it, and the notes it was given."""
    sources = [f"meeting:{value}" for value in ids]
    commitments = (await ctx.session.scalars(select(CommitmentRecord).where(CommitmentRecord.source.in_(sources)))).all()
    states = (await ctx.session.scalars(select(MeetingStateRecord).where(MeetingStateRecord.meeting_id.in_(ids)))).all()
    state = next((row for row in states if (row.notes_text or "").strip()), None)
    return {
        "commitments": [{"side": row.owner_side, "text": row.text, "due": lookup.local_time(row.due_at, ctx.tz), "status": row.status} for row in commitments],
        "notes_the_deal_cycle_has": {"from": state.notes_source, "text": _clip(state.notes_text, NOTES_CHARS), "link": state.notes_url} if state is not None else None,
    }


async def _earlier(ctx: ToolContext, meeting: Any) -> list[dict[str, Any]]:
    """The meetings before this one with the same account or deal. The page's list is the account's newest, whenever they are."""
    anchor = m.c.company_id == meeting.account.id if meeting.account else m.c.deal_id == meeting.deal.id if meeting.deal else None
    if anchor is None or meeting.scheduled_at is None:
        return []
    at = meeting.scheduled_at.replace(tzinfo=None)
    query = select(m.c.id, m.c.title, m.c.scheduled_at, m.c.status, m.c.ai_summary, _has_notes().label("has_notes"), _has_transcript().label("has_transcript")).where(anchor, m.c.scheduled_at < at, m.c.id != meeting.id, privacy.meetings_seen(m, await privacy.viewer(ctx.session, ctx.actor.user_id))).order_by(m.c.scheduled_at.desc()).limit(EARLIER)
    return [{"id": row.id, "title": row.title, "url": ctx.ref("meeting", row.id, row.title), "at": lookup.local_time(row.scheduled_at, ctx.tz), "status": row.status, "summary": row.ai_summary, "has_notes": bool(row.has_notes), "has_transcript": bool(row.has_transcript)} for row in (await ctx.session.execute(query)).all()]


async def get_meeting(ctx: ToolContext, p: MeetingParams) -> dict[str, Any]:
    meeting = await meetings_api.get_meeting(p.meeting_id, ctx.session, ctx.actor)
    recording = dict(meeting.recording or {})
    transcript = recording.pop("transcript", None)
    # tl;dv's highlights are its reading of the transcript: with the words themselves asked for, they'd push those out of the result.
    for kept_elsewhere in ("notes", "meeting", *(("highlights",) if p.include_transcript and transcript else ())):
        recording.pop(kept_elsewhere, None)
    outcome = {key: _clip(value, NOTES_CHARS) if isinstance(value, str) else value for key, value in meeting.outcome.model_dump(mode="json").items()}
    # In the order a long result is cut from the end: what was said first, the transcript last.
    return {
        "title": meeting.title, "url": ctx.ref("meeting", meeting.id, meeting.title), "at": lookup.local_time(meeting.scheduled_at, ctx.tz), "status": meeting.status, "duration_minutes": meeting.duration_minutes,
        "account": {"name": meeting.account.name, "url": ctx.ref("account", meeting.account.id, meeting.account.name)} if meeting.account else None,
        "deal": {"name": meeting.deal.name, "url": ctx.ref("deal", meeting.deal.id, meeting.deal.name)} if meeting.deal else None,
        "rep": meeting.rep.name if meeting.rep else None, "sdr": meeting.sdr.name if meeting.sdr else None, "level": meeting.call_level,
        "attendees": [{"name": a.name or a.email, "title": a.title, "ours": a.internal or None} for a in meeting.attendees],
        **await _extras(ctx, [meeting.id, *([meeting.twin_id] if meeting.twin_id else [])]),
        "outcome": outcome, "tldv_notes": _clip(meeting.notes, NOTES_CHARS),
        "notetaker_notes": [{"from": note.provider_label, "text": _clip(note.text, NOTES_CHARS), "doc": note.doc_url} for note in meeting.notetaker_notes[:2]],
        "recording": recording or None, "recording_page": meeting.recording_page, "speakers": [speaker.model_dump(mode="json", include={"name", "share"}) for speaker in meeting.speakers],
        "brief": _clip(meeting.brief, BRIEF_CHARS), "story": _clip(meeting.story, BRIEF_CHARS), "earlier": await _earlier(ctx, meeting),
        "transcript": transcript_parts(transcript_lines(transcript), p.about) if p.include_transcript and transcript else ("available" if transcript else None),
    }  # fmt: skip


TOOLS = [
    Tool("find_meetings", "Find meetings by company, person, deal or dates, in the past or to come, with who was on them and whether notes, a transcript or a recording exist. "
         "Use for any question about a meeting someone names or describes, and for a list of meetings between two dates.", FindMeetingsParams, find_meetings, "Looking for meetings", _asked),
    Tool("get_meeting", "One meeting by its id: attendees, what was committed to, the outcome and notes (the notetakers' and tl;dv's), what tl;dv captured (highlights, action items, risks, "
         "follow-up draft), the prep brief and the earlier meetings. Ask for the transcript when there are no notes or exact words matter.", MeetingParams, get_meeting, "Reading a meeting", lambda p: "Read the meeting"),
]
