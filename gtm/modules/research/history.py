"""What we've already said to a prospect, and what they said back: the calls (with notes, recordings and transcripts),
emails, meetings and notes a follow-up should build on, newest first, each one a CRM source a brief can cite.

Calls come from three places: logged calls (notes and disposition), browser recordings (Whisper transcript and AI
summary) and Aircall's conversation intelligence (a ``transcript`` row). tl;dv meetings leave a meeting row and a
transcript row. The call log the panel shows reads only the first of these.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import JSON, String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import recordings as tldv
from gtm.modules.meetings import repo as meetings_repo
from gtm.modules.research.sources import Registry, Source
from gtm.platform.domains import is_ours
from gtm.platform.types import utc_now_naive

ACTIVITIES = _activities = table(
    "activities", column("id", UUID), column("contact_id", UUID), column("deal_id", UUID), column("type", String), column("source", String),
    column("created_at"), column("content", Text), column("ai_summary", Text), column("email_subject", String), column("email_from", String),
    column("call_outcome", String), column("call_duration"), column("metadata", JSON), column("created_by_id", UUID),
    column("external_source_id", String), column("medium", String), column("email_to", Text), column("email_cc", Text), column("email_bcc", Text),
)  # fmt: skip
_recordings = table("call_recordings", column("id", UUID), column("contact_id", UUID), column("created_at"), column("transcript", Text),
                    column("ai_summary", Text), column("ai_disposition", String), column("status", String), column("deleted_at"))  # fmt: skip
_meetings = table("meetings", column("id", UUID), column("title", String), column("scheduled_at"), column("status", String), column("ai_summary", Text),
                  column("raw_notes", Text), column("next_steps", Text), column("attendees", JSON), column("is_internal"), column("company_id", UUID),
                  column("external_source", String), column("owner_user_id", UUID), column("synced_by_user_id", UUID), column("deal_id", UUID))  # fmt: skip

_owners = table("contacts", column("id", UUID), column("assigned_to_id", UUID), column("sdr_id", UUID))
LIMIT = 12
EXCERPT = 900  # characters of a note or summary
TRANSCRIPT = 2500  # characters of a transcript


def _squash(text: object, limit: int) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


@dataclass
class Touch:
    at: datetime
    key: str
    title: str
    said: str  # what was said, as much as we have: notes, summary, transcript excerpt


@dataclass
class History:
    touches: list[Touch] = field(default_factory=list)
    calls: int = 0  # calls we've placed, connected or not
    conversations: int = 0  # calls they picked up
    replies: int = 0  # emails they sent us
    meetings: int = 0  # meetings with them that were held

    @property
    def spoken(self) -> bool:
        """Whether we've actually been in a conversation with them (a call they picked up, a reply, a meeting)."""
        return bool(self.conversations or self.replies or self.meetings)

    def listing(self) -> str:
        if not self.touches:
            return "- nothing yet: this is the first touch"
        return "\n".join(f"- [{t.key}] {t.title}: {t.said or '(no notes)'}" for t in self.touches)


def _call_text(row) -> str:
    meta = row.metadata if isinstance(row.metadata, dict) else {}
    ci = meta.get("conversation_intelligence") if isinstance(meta.get("conversation_intelligence"), dict) else {}
    parts = [row.ai_summary, row.content, ci.get("summary"), "; ".join(map(str, ci.get("action_items") or []))]
    return _squash(" · ".join(str(p) for p in parts if p), EXCERPT)


async def for_prospect(session: AsyncSession, prospect_id: uuid.UUID, email: str | None, registry: Registry, limit: int = LIMIT) -> History:
    """Their calls, recordings, emails, meetings and notes, newest first, registered as sources."""
    a = _activities
    history = History()
    ref = {"type": "prospect", "id": str(prospect_id)}
    # Briefs are stored on the prospect: only clearly mapped mail and meetings reach them (gtm.modules.mailboxes.privacy).
    owners = (await session.execute(select(_owners.c.assigned_to_id, _owners.c.sdr_id).where(_owners.c.id == prospect_id))).first()
    seen_by = await privacy.for_record(session, *(owners or (None, None)))
    rows = (await session.execute(
        # tl;dv's own "meeting" and "transcript" activities repeat the meeting row below, which carries the recording.
        select(a).where(a.c.contact_id == prospect_id, a.c.type.in_(("call", "transcript", "email", "note", "linkedin", "whatsapp")),
                        or_(a.c.external_source_id.is_(None), ~a.c.external_source_id.like("tldv:%")),
                        privacy.emails_seen(a, seen_by))
        .order_by(a.c.created_at.desc()).limit(limit * 3)
    )).all()  # fmt: skip
    calls: dict[str, dict] = {}
    for row in rows:
        meta = row.metadata if isinstance(row.metadata, dict) else {}
        kind = (row.type or "").lower()
        if kind == "call":
            key = str(meta.get("call_id") or row.id)
            entry = calls.setdefault(key, {"row": row, "outcomes": set()})
            if row.call_outcome:
                entry["outcomes"].add(row.call_outcome)
            continue
        if kind == "email":
            sender = row.email_from or ""
            side = "We emailed" if is_ours(sender) else "They emailed"
            history.replies += side == "They emailed"
            said = _squash(meta.get("thread_latest_message_text") or row.ai_summary or row.content or row.email_subject, EXCERPT)
            title = f"{side}{f' · {row.email_subject}' if row.email_subject else ''} · {row.created_at:%d %b %Y}"
        elif kind == "transcript":
            ci = meta.get("conversation_intelligence") if isinstance(meta.get("conversation_intelligence"), dict) else {}
            said = _squash(ci.get("summary") or row.ai_summary, EXCERPT) + " — " + _squash(ci.get("transcription") or row.content, TRANSCRIPT)
            title = f"{'Call' if row.source == 'aircall' else 'Meeting'} transcript · {row.created_at:%d %b %Y}"
        else:
            said = _squash(row.ai_summary or row.content, EXCERPT)
            title = f"{kind.title()} · {row.created_at:%d %b %Y}"
        history.touches.append(Touch(row.created_at, f"crm:activity:{row.id}", title, said))
    for entry in calls.values():
        row = entry["row"]
        meta = row.metadata if isinstance(row.metadata, dict) else {}
        outcome = meta.get("call_disposition") or ", ".join(sorted(entry["outcomes"])) or "no outcome logged"
        history.calls += 1
        if any(str(o).lower() in ("connected", "answered", "completed", "callback") for o in entry["outcomes"]) or (row.call_duration or 0) >= 60:
            history.conversations += 1
        history.touches.append(Touch(row.created_at, f"crm:activity:{row.id}", f"Call · {outcome} · {row.created_at:%d %b %Y}", _call_text(row)))
    recordings = (await session.execute(
        select(_recordings).where(_recordings.c.contact_id == prospect_id, _recordings.c.deleted_at.is_(None), _recordings.c.status == "done")
        .order_by(_recordings.c.created_at.desc()).limit(4)
    )).all()  # fmt: skip
    for rec in recordings:
        said = _squash(rec.ai_summary, EXCERPT) + (f" — {_squash(rec.transcript, TRANSCRIPT)}" if rec.transcript else "")
        history.touches.append(Touch(rec.created_at, f"crm:recording:{rec.id}", f"Recorded call · {rec.ai_disposition or 'no outcome'} · {rec.created_at:%d %b %Y}", said))
    attending = [_meetings.c.attendees.cast(String).contains(str(prospect_id))]
    if email:
        attending.append(func.lower(_meetings.c.attendees.cast(String)).contains(email.strip().lower()))
    found = (await session.execute(
        select(_meetings).where(or_(*attending), _meetings.c.is_internal.is_not(True), _meetings.c.scheduled_at.is_not(None), privacy.meetings_seen(_meetings, seen_by))
        .order_by(_meetings.c.scheduled_at.desc()).limit(8)
    )).all()  # fmt: skip
    # A call tl;dv recorded is two rows (the calendar's and tl;dv's): list it once, as the calendar meeting with what was said.
    twins = tldv.pair(found, await meetings_repo.internal_domains(session))
    by_id = {m.id: m for m in found}
    meetings = [m for m in found if not (tldv.is_recording(m) and m.id in twins)][:4]
    for m in meetings:
        recorded = by_id.get(twins.get(m.id))
        notes = [m.ai_summary, m.raw_notes, m.next_steps] if (m.ai_summary or m.raw_notes) else [recorded.ai_summary, recorded.raw_notes, recorded.next_steps] if recorded else []
        said = _squash(" · ".join(str(p) for p in (notes[0], notes[1], f"Next steps: {notes[2]}" if notes[2] else None) if p), EXCERPT) if notes else ""
        when = m.scheduled_at
        history.meetings += (m.status or "scheduled").lower() not in ("cancelled", "canceled", "rescheduled", "no_show") and when <= utc_now_naive()
        history.touches.append(Touch(when, f"crm:meeting:{m.id}", f"Meeting · {m.title or 'Meeting'} · {when:%d %b %Y} ({m.status or 'scheduled'})", said))
    history.touches.sort(key=lambda t: t.at, reverse=True)
    history.touches = history.touches[:limit]
    for touch in history.touches:
        target = {"type": "meeting", "id": touch.key.rsplit(":", 1)[1]} if touch.key.startswith("crm:meeting:") else ref
        registry.add(Source(touch.key, "crm", touch.title, ref=target))
    return history
