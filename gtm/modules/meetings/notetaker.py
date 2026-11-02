"""Notes from the notetakers people already use, brought in from their mailbox and filed on the meeting they're from.

Granola, Gemini ("Notes by Gemini"), Google Meet transcripts, Otter, Fireflies, Fathom, Zoom's AI Companion, Read.ai, tl;dv
and Fyxer email the notes after a call. The mailbox sync hands each email to ``capture`` before anything else: a
notetaker's email is kept here, whole, and never logged as a sales email. Nothing here calls an AI; the notes are the
notetaker's own words.

Which meeting: the mailbox owner's meetings from 18 hours before the email to 15 minutes after it (notes arrive once a
call ends). A meeting whose join link is in the email wins; then the one whose title the subject names, looking at the
whole team's meetings if the mailbox owner has none by that name. When the subject names no meeting and only one ended
in the three hours before, that one. Anything else stays unmatched rather than guessed: a subject naming another meeting
is never placed by the time it arrived. Notes placed that way before this rule stay on record, and don't show.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, column, func, or_, select, table, true
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.meetings.repo import meetings

BEFORE = timedelta(hours=18)
AFTER = timedelta(minutes=15)
JUST_ENDED = timedelta(hours=3)
TEAM_MEETINGS = 200
MAX_TEXT = 40_000
SAME_NAME = 0.5  # The share of the words in a note's subject a meeting's title needs to be the meeting it names.

notes_table = table(
    "meeting_notes", column("id", UUID), column("meeting_id", UUID), column("user_id", UUID), column("provider", String),
    column("message_id", String), column("subject", Text), column("sender", String), column("received_at", DateTime),
    column("text", Text), column("doc_url", Text), column("matched_by", String), column("created_at", DateTime),
    column("client_joined", String), column("client_joined_why", Text),
)  # fmt: skip


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    senders: tuple[str, ...]  # whole addresses, or domains (subdomains count: e.read.ai is read.ai)
    subject: re.Pattern[str] | None = None  # when the vendor also sends other mail, what a notes email's subject says


NOTES_SUBJECT = re.compile(r"notes|summary|recap|transcript|action items|highlights|meeting|call with|recording", re.I)
PROVIDERS = (
    Provider("gemini", "Gemini", ("gemini-notes@google.com",)),
    Provider("google_meet", "Google Meet", ("meet-recordings-noreply@google.com",), re.compile(r"transcript|notes|recording", re.I)),
    Provider("granola", "Granola", ("granola.so", "granola.ai"), NOTES_SUBJECT),
    Provider("otter", "Otter", ("otter.ai",), NOTES_SUBJECT),
    Provider("fireflies", "Fireflies", ("fireflies.ai",), NOTES_SUBJECT),
    Provider("fathom", "Fathom", ("fathom.video",), NOTES_SUBJECT),
    Provider("zoom", "Zoom AI Companion", ("zoom.us",), re.compile(r"meeting (summary|assets)|summary of", re.I)),
    Provider("read", "Read.ai", ("read.ai",), NOTES_SUBJECT),
    Provider("tldv", "tl;dv", ("tldv.io",), NOTES_SUBJECT),
    Provider("fyxer", "Fyxer", ("fyxer.com",), NOTES_SUBJECT),
)
LABELS = {p.key: p.label for p in PROVIDERS}
NOT_NOTES = re.compile(r"couldn.?t record|could not record|invit|webinar|newsletter|your plan|trial|upgrade|receipt|invoice|password|verify", re.I)
MEET_CODE = re.compile(r"meet\.google\.com/([a-z]{3}-[a-z]{4}-[a-z]{3})", re.I)
ZOOM_ID = re.compile(r"zoom\.us/j/(\d{9,11})", re.I)
DOC = re.compile(r"https://docs\.google\.com/document/d/[\w-]+", re.I)
# What notetakers wrap a meeting's title in: 'Notes: "Acme <> Beacon" Oct 29, 2026', "Meeting recap: …", "… - Summary".
DECOR = re.compile(r"^(re|fwd?|notes|meeting notes|your meeting notes|summary|meeting summary|recap|meeting recap|transcript|action items)( for| from| of)?\s*[:\-–]\s*"
                   r"|\s*meeting notes and ai answers are ready.*$|[\"“”]|\s[-–|]\s(notes|summary|recap|transcript)$|\b(\d{1,2} \w{3,9} \d{4}|\w{3,9} \d{1,2},? \d{4}|\d{4}-\d{2}-\d{2})\b.*$", re.I)  # fmt: skip
COMMON = frozenset("beacon meeting call demo intro sync with and the for notes summary recap".split())


def provider_of(sender: str, subject: str) -> Provider | None:
    """The notetaker that sent this email, if it's one and the email is a meeting's notes."""
    address = (sender or "").strip().lower()
    domain = address.rsplit("@", 1)[-1]
    for p in PROVIDERS:
        if any(address == s if "@" in s else domain == s or domain.endswith(f".{s}") for s in p.senders):
            if NOT_NOTES.search(subject or "") or (p.subject is not None and not p.subject.search(subject or "")):
                return None
            return p
    return None


def title_of(subject: str) -> str:
    cleaned = subject or ""
    for _ in range(3):
        cleaned = DECOR.sub("", cleaned).strip()
    return cleaned


def _words(text: str | None) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if w not in COMMON}


def _shared(wanted: set[str], title: str | None) -> float:
    return len(wanted & _words(title)) / len(wanted)


def _codes(text: str | None) -> set[str]:
    return {c.lower() for c in MEET_CODE.findall(text or "")} | set(ZOOM_ID.findall(text or ""))


def received(date_header: str, internal_date: int) -> datetime:
    """When the email arrived, naive UTC like the meetings table."""
    if internal_date:
        return datetime.fromtimestamp(internal_date, UTC).replace(tzinfo=None)
    try:
        parsed = parsedate_to_datetime(date_header)
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC).replace(tzinfo=None)
    except (TypeError, ValueError):
        return datetime.now(UTC).replace(tzinfo=None)


def best_meeting(rows: list[Any], subject: str, text: str, at: datetime) -> tuple[uuid.UUID | None, str | None]:
    """(the meeting these notes are from, how it was matched), or (None, None) when it isn't clear."""
    codes = _codes(text)
    linked = [r for r in rows if codes & _codes(r.meeting_url)]
    if len(linked) == 1:
        return linked[0].id, "link"
    wanted = _words(title_of(subject))
    if wanted:
        scored = sorted(((_shared(wanted, r.title), -abs((at - r.scheduled_at).total_seconds()), r.id) for r in rows), reverse=True)
        if scored and scored[0][0] >= SAME_NAME and (len(scored) == 1 or scored[0][:2] != scored[1][:2]):
            return scored[0][2], "title"
        return None, None  # it names a meeting, and this isn't it, whenever it arrived
    ended = [r for r in rows if at - JUST_ENDED <= r.scheduled_at <= at]
    if len(ended) == 1:
        return ended[0].id, "time"
    return None, None


def names_another(subject: str | None, matched_by: str | None, title: str | None) -> bool:
    """Notes placed by when they arrived, whose subject names a different meeting: these were never this meeting's. One word in common, like "daily", doesn't make it the same meeting."""
    wanted = _words(title_of(subject or ""))
    return matched_by == "time" and bool(wanted) and _shared(wanted, title) < SAME_NAME


async def candidates(session: AsyncSession, user_id: uuid.UUID, email: str, at: datetime) -> list[Any]:
    """The mailbox owner's meetings around when the notes arrived: theirs, synced from their calendar, or with them invited."""
    m = meetings
    invited = func.coalesce(func.cast(m.c.attendees, Text), "").ilike(f"%{email.lower()}%") if email else None
    mine = or_(m.c.owner_user_id == user_id, m.c.synced_by_user_id == user_id, *([invited] if invited is not None else []))
    return await _around(session, at, mine, 20)


async def _around(session: AsyncSession, at: datetime, whose: Any, limit: int) -> list[Any]:
    m = meetings
    query = (
        select(m.c.id, m.c.title, m.c.scheduled_at, m.c.meeting_url)
        .where(whose, m.c.scheduled_at >= at - BEFORE, m.c.scheduled_at <= at + AFTER, func.coalesce(m.c.status, "") != "cancelled",
               func.coalesce(m.c.external_source, "") != "tldv")
        .order_by(m.c.scheduled_at.desc())
        .limit(limit)
    )  # fmt: skip
    return list((await session.execute(query)).all())


async def capture(session: AsyncSession, *, user_id: uuid.UUID, mailbox: str, message_id: str, sender: str, subject: str, text: str,
                  date_header: str = "", internal_date: int = 0, doc_link: str = "") -> bool:  # fmt: skip
    """Keep a notetaker's email on its meeting. True when it was a notetaker's email (kept or already kept), so the
    sync logs nothing else for it; False for any other email."""
    provider = provider_of(sender, subject)
    if provider is None:
        return False
    at = received(date_header, internal_date)
    body = re.sub(r"\n{3,}", "\n\n", (text or "").replace("\r\n", "\n")).strip()[:MAX_TEXT]
    meeting_id, how = best_meeting(await candidates(session, user_id, mailbox, at), subject, body, at)
    if meeting_id is None and _words(title_of(subject)):
        # A teammate's meeting: notes reach everyone invited, and not everyone has it on their calendar.
        meeting_id, how = best_meeting(await _around(session, at, true(), TEAM_MEETINGS), subject, body, at)
    doc = DOC.search(doc_link) or DOC.search(body)
    await session.execute(
        insert(notes_table).values(
            id=uuid.uuid4(), meeting_id=meeting_id, user_id=user_id, provider=provider.key, message_id=message_id[:512], subject=subject or "",
            sender=(sender or "")[:320], received_at=at, text=body, doc_url=doc.group(0) if doc else None, matched_by=how,
        ).on_conflict_do_nothing(constraint="uq_meeting_notes_user_message")
    )  # fmt: skip
    return True


async def for_meeting(session: AsyncSession, meeting_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    """The notes filed on these meetings (a meeting and its tl;dv twin), newest first, each set once however many
    attendees' mailboxes it reached."""
    if not meeting_ids:
        return []
    n = notes_table
    rows = (await session.execute(
        select(n, meetings.c.title.label("meeting_title")).join(meetings, meetings.c.id == n.c.meeting_id).where(n.c.meeting_id.in_(meeting_ids)).order_by(n.c.received_at.desc())
    )).all()  # fmt: skip
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    out = []
    for r in rows:
        if names_another(r.subject, r.matched_by, r.meeting_title):
            continue
        key = (r.provider, title_of(r.subject).lower() or r.text[:200])
        if key in seen:
            # Another mailbox's copy: what one of them knows counts for the set.
            seen[key]["doc_url"] = seen[key]["doc_url"] or r.doc_url
            seen[key]["client_joined"] = seen[key]["client_joined"] or r.client_joined
            seen[key]["client_joined_why"] = seen[key]["client_joined_why"] or r.client_joined_why
            continue
        seen[key] = {"id": r.id, "provider": r.provider, "provider_label": LABELS.get(r.provider, r.provider), "subject": r.subject,
                    "received_at": r.received_at, "text": r.text, "doc_url": r.doc_url, "user_id": r.user_id,
                    "client_joined": r.client_joined, "client_joined_why": r.client_joined_why}  # fmt: skip
        out.append(seen[key])
    return out
