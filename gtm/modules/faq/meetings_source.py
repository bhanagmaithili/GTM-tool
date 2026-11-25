"""FAQ suggestions from meetings: a client's question in a call's transcript, and how the rep answered it in the next turns. Rules only, no AI.

Text read, one per call: the notes the deal cycle found (``deal_cycle_meetings.notes_text``, a notetaker's speaker-labelled transcript; stored up to ``NOTES_STORE_CHARS``, but older rows were cut at 40,000) and tl;dv's transcript segments on the call's recording (or on its paired recording), each a fallback for the other.
Notes cut at the cap, empty, or with no turns give way to tl;dv when it has turns; when both have turns the one with more turns is read (never merged), and a call is counted once whichever it is.
Short notes with no speakers (Gemini summaries) are not read: a question can't be told from a topic there.

Reading the real Gemini shape (BOM, CRLF, summary first, standalone timestamp lines, plain "Full Name: text" turns), the question shape, the answer pairing and the side rules live in ``meeting_parse``.
Whose side a speaker is: ours when the name is a CRM user or an invite attendee on an internal domain; theirs when the name matches an outside attendee, or (a call with at least one outside attendee) matches nobody on our side. A speaker we can't place on a call with nobody outside is dropped.
Privacy: only calls clearly mapped to an account (``meeting_mapped``), none a rep ignored, none with nobody outside Beacon, none owned by or synced from a mailbox on the not-synced list.
Sales and Partnerships calls alike (one FAQ list for everyone; Marketing's are left alone): ``Reading.partner`` names the Partnerships ones. The same privacy rules apply to both.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import String, case, column, func, select, table, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import words
from gtm.modules.faq.meeting_extract import ParsedCall, select as select_extractor
from gtm.modules.faq.meeting_parse import Turn, clean_pair, name_key, pairs_of, questions_in, segment_turns, side_of, sides, turns_of
from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import recordings, work
from gtm.modules.meetings.repo import internal_domains, meetings
from gtm.modules.dealcycle.vocabulary import MAX_NOTES_CHARS, NOTES_STORE_CHARS
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

LOOKBACK_DAYS = 14
_state = table("deal_cycle_meetings", column("meeting_id", UUID(as_uuid=True)), column("notes_state", String), column("notes_text", String))
_companies = table("companies", column("id", UUID(as_uuid=True)), column("name", String), column("domain", String))


@dataclass(frozen=True)
class Candidate:
    call: uuid.UUID
    question: str
    answer: str
    link: uuid.UUID | None = None  # an activity holding the transcript, when there is one


@dataclass
class Reading:
    """What one pass over the calls found, with the plain counts the Suggestions tab shows."""

    found: list[Candidate]
    calls: int = 0  # calls with a text we looked at
    no_turns: int = 0  # of those, calls with no speaker turns (a summary only)
    cut: int = 0  # of those, calls whose text read is still cut at the cap (no complete tl;dv copy to fall back to)
    notes_text: int = 0  # calls read from the deal cycle's notes
    tldv: int = 0  # calls read from tl;dv's transcript segments
    cut_at_cap: int = 0  # calls whose notes were cut at the cap and were read from tl;dv instead
    partner: set[uuid.UUID] = field(default_factory=set)  # the calls that are Partnerships'
    partner_calls: int = 0  # of the calls read, how many are Partnerships'
    method: str = "rules"  # which extractor ran: "rules" or "model"
    note: str | None = None  # the model's plain note (calls, spend today, cap reached, why rules were used for a call)

    def sources(self) -> dict[str, int]:
        return {"notes_text": self.notes_text, "tldv": self.tldv, "cut_at_cap": self.cut_at_cap, "still_cut": self.cut}


def is_cut(body: str) -> bool:
    """Notes stopped at a cap: an older row, cut at the deal cycle's former 40,000, or one at the storage cap."""
    return len(body) == MAX_NOTES_CHARS or len(body) >= NOTES_STORE_CHARS


async def candidates(session: AsyncSession, now: datetime) -> list[Candidate]:
    return (await read(session, now)).found


async def read(session: AsyncSession, now: datetime) -> Reading:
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
        select(m.id, m.title, m.company_id, m.scheduled_at, m.attendees, m.external_source, func.coalesce(m.workspace, "sales").label("ws"))
        .where(*window, m.scheduled_at >= since, func.coalesce(m.is_internal, False).is_(False), func.coalesce(m.workspace, "sales").in_((workspace.SALES, workspace.PARTNER)), m.id.not_in(work.not_client_ids()), privacy.meeting_mapped(meetings),
               *([func.coalesce(m.owner_user_id.in_(skip), False).is_(False), func.coalesce(m.synced_by_user_id.in_(skip), False).is_(False)] if skip else []))
    )).all()  # fmt: skip
    # A recording paired with a calendar call is read as that call, so one call is never two; one whose calendar twin was left out stays left out.
    todo = [r for r in allowed if not (r.external_source == "tldv" and r.id in twin)]
    ids = [r.id for r in todo]
    notes = dict((await session.execute(select(_state.c.meeting_id, _state.c.notes_text).where(_state.c.meeting_id.in_(ids), _state.c.notes_state == "found"))).all()) if ids else {}
    names = {i: (n, d) for i, n, d in (await session.execute(select(_companies.c.id, _companies.c.name, _companies.c.domain))).all()}
    team = {name_key(n) for n in (await session.scalars(select(UserRecord.name).where(func.length(UserRecord.name) > 0))).all() if n}
    found: list[Candidate] = []
    reading = Reading(found)
    reading.partner = {r.id for r in todo if r.ws in (workspace.PARTNER,)}
    extractor, model = await select_extractor(session, now)
    reading.method = "model" if model is not None else "rules"
    for row in todo:
        body = notes.get(row.id) or ""
        turns, cut = turns_of(body), is_cut(body)
        partner = by_id.get(twin.get(row.id)) if row.id in twin else by_id.get(row.id) if row.external_source == "tldv" else None  # by_id rows carry research_data; the allowed row does not (a recording with no calendar twin crashed the whole read)
        recording = partner.research_data.get("tldv") if partner is not None and isinstance(partner.research_data, dict) else None
        spoken = segment_turns(recording)
        from_tldv = bool(spoken) and (not turns or cut or len(spoken) > len(turns))
        if from_tldv:
            turns = spoken
        if body or turns:
            reading.calls += 1
            reading.no_turns += not turns
            reading.tldv += from_tldv
            reading.notes_text += bool(turns) and not from_tldv
            reading.cut_at_cap += cut and from_tldv
            reading.cut += cut and not from_tldv
            reading.partner_calls += row.id in reading.partner
        ours, theirs = sides(row.attendees, team, internal)
        outsider = bool(theirs)
        company, domain = names.get(row.company_id, (None, None))
        identity = words.identity_words(company, (domain or "").split(".")[0]) | {w for k in (ours | theirs) for w in k.split() if len(w) >= 3}
        link = await _activity_of(session, row.id)
        # THE SEAM: any extractor yields QAPairs; the cleaning below, and everything after it, is the same for all of them.
        for pair in await extractor.extract(ParsedCall(row.id, turns, ours, theirs, outsider)):
            if clean_pair(pair.question, pair.answer, identity | pair.names):
                found.append(Candidate(row.id, pair.question, pair.answer, link))
    if model is not None:
        await model.save()
        reading.note = model.note()
    return reading


async def _activity_of(session: AsyncSession, meeting_id: uuid.UUID) -> uuid.UUID | None:
    """The transcript activity the deal cycle logged for this meeting (it carries the meeting id), so a suggestion can lead back to the call."""
    return await session.scalar(text("SELECT id FROM activities WHERE type = 'transcript' AND (external_source_id = :key OR metadata->>'meeting_id' = :mid) ORDER BY created_at LIMIT 1"), {"key": f"notes:{meeting_id}", "mid": str(meeting_id)})


__all__ = ["Candidate", "Reading", "Turn", "candidates", "pairs_of", "questions_in", "read", "segment_turns", "side_of", "sides", "turns_of"]
