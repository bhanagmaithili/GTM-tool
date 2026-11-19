"""FAQ suggestions from meetings: a client's question in a call's transcript, and how the rep answered it in the next turns. Rules only, no AI.

Text read (in this order, one text per call): the notes the deal cycle found (``deal_cycle_meetings.notes_text``, a notetaker's speaker-labelled transcript, cut at 40,000 characters, so a long call's tail is missed), else tl;dv's transcript segments on the call's recording.
Short notes with no speakers (Gemini summaries) are not read: a question can't be told from a topic there.

Whose side a speaker is: ours when the name is a CRM user or an invite attendee on an internal domain; theirs when the name matches an outside attendee, or (a call with at least one outside attendee) matches nobody on our side. A speaker we can't place on a call with nobody outside is dropped.
Privacy: only calls clearly mapped to an account (``meeting_mapped``), none a rep ignored, none with nobody outside Beacon, none owned by or synced from a mailbox on the not-synced list.
Only Sales-workspace calls: a Partnerships call is left alone until a decision says otherwise.
"""
from __future__ import annotations

import re
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, case, column, func, select, table, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import words
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import recordings, work
from gtm.modules.meetings.repo import internal_domains, meetings
from gtm.platform.domains import is_internal_address
from gtm.platform.identity import UserRecord

LOOKBACK_DAYS = 14
MIN_QUESTION_WORDS = 3
MAX_ANSWER_TURNS = 3
_state = table("deal_cycle_meetings", column("meeting_id", UUID(as_uuid=True)), column("notes_state", String), column("notes_text", String))
_companies = table("companies", column("id", UUID(as_uuid=True)), column("name", String), column("domain", String))
# "Name: words", optionally after a timestamp or inside bold marks, as Gemini and Otter write a transcript.
_TURN = re.compile(r"^\s*(?:\[?\(?\d{1,2}:\d{2}(?::\d{2})?\)?\]?\s*)?\**([A-Z][^:\n*]{1,59}?)\**\s*:\**\s*(.*)$")
_STAMP = re.compile(r"^\s*\[?\(?\d{1,2}:\d{2}(?::\d{2})?\)?\]?\s*$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
# Headings in notes that look like "Name:" and are not a person.
_NOT_SPEAKERS = frozenset("notes note summary action items next steps transcript attendees agenda details decisions topics highlights overview recap questions answers update key points".split())


@dataclass(frozen=True)
class Turn:
    speaker: str
    text: str


@dataclass(frozen=True)
class Candidate:
    call: uuid.UUID
    question: str
    answer: str
    link: uuid.UUID | None = None  # an activity holding the transcript, when there is one


def turns_of(transcript: str) -> list[Turn]:
    """Speaker turns from labelled lines. A line with no label continues the turn above; a text with no labels gives none."""
    turns: list[list[str]] = []
    for line in transcript.splitlines():
        if not line.strip() or _STAMP.match(line):
            continue
        found = _TURN.match(line)
        if found and len(found.group(1).split()) <= 5 and not set(_key(found.group(1)).split()) <= _NOT_SPEAKERS:
            turns.append([found.group(1).strip(), found.group(2).strip()])
        elif turns:
            turns[-1][1] += " " + line.strip()
    merged: list[Turn] = []
    for speaker, spoken in turns:
        if merged and merged[-1].speaker == speaker:
            merged[-1] = Turn(speaker, f"{merged[-1].text} {spoken}".strip())
        elif spoken:
            merged.append(Turn(speaker, spoken))
    return merged


def segment_turns(recording: dict[str, Any] | None) -> list[Turn]:
    """tl;dv's stored transcript segments ({speaker, text}) as turns."""
    payload = (recording or {}).get("transcript")
    segments = payload.get("data") if isinstance(payload, dict) else None
    lines = [f"{str(s.get('speaker') or '').strip()}: {str(s.get('text') or '').strip()}" for s in segments if isinstance(s, dict) and s.get("speaker") and s.get("text")] if isinstance(segments, list) else []
    return turns_of("\n".join(lines))


def _key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", name.lower()).split())


def sides(attendees: Any, team: set[str], internal: set[str]) -> tuple[set[str], set[str]]:
    """(our names, their names) as keys, from the invite and our users."""
    ours, theirs = set(team), set()
    for person in attendees if isinstance(attendees, list) else []:
        if not isinstance(person, dict):
            continue
        email = str(person.get("email") or "").strip().lower()
        keys = {k for k in (_key(str(person.get("name") or "")), _key(email.split("@")[0].replace(".", " "))) if k}
        (ours if is_internal_address(email, internal) else theirs).update(keys)
    return ours, theirs


def side_of(speaker: str, ours: set[str], theirs: set[str], has_outsider: bool) -> str | None:
    """'ours', 'theirs', or None when unsure. A first name alone counts when exactly one side has it."""
    key = _key(speaker)
    if not key:
        return None
    if key in ours and key not in theirs:
        return "ours"
    if key in theirs and key not in ours:
        return "theirs"
    first = key.split()[0]
    mine, other = any(k.split()[0] == first for k in ours), any(k.split()[0] == first for k in theirs)
    if mine != other:
        return "ours" if mine else "theirs"
    if mine and other:
        return None
    return "theirs" if has_outsider else None


def questions_in(spoken: str) -> list[str]:
    found = []
    for sentence in (s.strip() for s in _SENTENCE.split(spoken)):
        if 15 <= len(sentence) <= words.MAX_QUESTION and sentence.endswith("?") and len(words.content_words(sentence)) >= MIN_QUESTION_WORDS:
            found.append(sentence)
    return found


def pairs_of(turns: list[Turn], ours: set[str], theirs: set[str], has_outsider: bool) -> list[tuple[str, str, frozenset[str]]]:
    """(question, the rep's answer, everyone's names) for each of their questions that our side answered in the turns straight after it. The last line of a cut transcript has no answer after it and is simply left out."""
    spoke = Counter(t.speaker for t in turns)
    kinds = [side_of(t.speaker, ours, theirs, has_outsider and spoke[t.speaker] >= 2) for t in turns]  # a name that matches nobody counts as theirs only if it speaks at least twice
    names = frozenset(w for t in turns for w in words.identity_words(t.speaker))
    found = []
    for index, turn in enumerate(turns):
        if kinds[index] != "theirs":
            continue
        reply = []
        for later, kind in zip(turns[index + 1 : index + 1 + MAX_ANSWER_TURNS], kinds[index + 1 :], strict=False):
            if kind != "ours":
                break
            reply.append(later.text)
        answer = " ".join(reply)[: words.MAX_ANSWER].strip()
        if reply and len(answer) >= words.MIN_ANSWER:
            found.extend((question, answer, names) for question in questions_in(turn.text))
    return found


async def candidates(session: AsyncSession, now: datetime) -> list[Candidate]:
    """Questions from the last two weeks of calls that can be read, each with the answer that followed."""
    m = meetings.c
    since = now - timedelta(days=LOOKBACK_DAYS)
    window = [m.scheduled_at >= since - recordings.WINDOW, m.scheduled_at <= now, func.coalesce(m.status, "") != "cancelled"]
    everything = (await session.execute(select(m.id, m.scheduled_at, m.company_id, m.attendees, m.external_source, case((m.external_source == "tldv", m.research_data)).label("research_data")).where(*window))).all()
    internal = await internal_domains(session)
    twin = recordings.pair(list(everything), internal)
    by_id = {row.id: row for row in everything}
    skip = list(await privacy.unsynced_users(session))
    allowed = (await session.execute(
        select(m.id, m.title, m.company_id, m.scheduled_at, m.attendees, m.external_source)
        .where(*window, m.scheduled_at >= since, func.coalesce(m.is_internal, False).is_(False), func.coalesce(m.workspace, "sales") == "sales", m.id.not_in(work.not_client_ids()), privacy.meeting_mapped(meetings),
               *([func.coalesce(m.owner_user_id.in_(skip), False).is_(False), func.coalesce(m.synced_by_user_id.in_(skip), False).is_(False)] if skip else []))
    )).all()  # fmt: skip
    # A recording paired with a calendar call is read as that call, so one call is never two; one whose calendar twin was left out stays left out.
    todo = [r for r in allowed if not (r.external_source == "tldv" and r.id in twin)]
    ids = [r.id for r in todo]
    notes = dict((await session.execute(select(_state.c.meeting_id, _state.c.notes_text).where(_state.c.meeting_id.in_(ids), _state.c.notes_state == "found"))).all()) if ids else {}
    names = {i: (n, d) for i, n, d in (await session.execute(select(_companies.c.id, _companies.c.name, _companies.c.domain))).all()}
    team = {_key(n) for n in (await session.scalars(select(UserRecord.name).where(func.length(UserRecord.name) > 0))).all() if n}
    found: list[Candidate] = []
    for row in todo:
        turns = turns_of(notes.get(row.id) or "")
        if not turns:
            partner = by_id.get(twin.get(row.id)) if row.id in twin else row if row.external_source == "tldv" else None
            recording = partner.research_data.get("tldv") if partner is not None and isinstance(partner.research_data, dict) else None
            turns = segment_turns(recording)
        ours, theirs = sides(row.attendees, team, internal)
        outsider = bool(theirs)
        company, domain = names.get(row.company_id, (None, None))
        identity = words.identity_words(company, (domain or "").split(".")[0]) | {w for k in (ours | theirs) for w in k.split() if len(w) >= 3}
        link = await _activity_of(session, row.id)
        for question, answer, spoken in pairs_of(turns, ours, theirs, outsider):
            everyone = identity | spoken
            if words.is_clean(question, everyone, strict=True) and words.is_clean(answer, everyone, strict=False):
                found.append(Candidate(row.id, question, answer, link))
    return found


async def _activity_of(session: AsyncSession, meeting_id: uuid.UUID) -> uuid.UUID | None:
    """The transcript activity the deal cycle logged for this meeting (it carries the meeting id), so a suggestion can lead back to the call."""
    return await session.scalar(text("SELECT id FROM activities WHERE type = 'transcript' AND (external_source_id = :key OR metadata->>'meeting_id' = :mid) ORDER BY created_at LIMIT 1"), {"key": f"notes:{meeting_id}", "mid": str(meeting_id)})


__all__ = ["Candidate", "Turn", "candidates", "pairs_of", "questions_in", "segment_turns", "sides", "turns_of"]
