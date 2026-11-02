"""Meetings marked held from what happened after them.

Reps rarely log an outcome, so held meetings went uncounted: the sales plan, the first meetings an AE owes a call on and
the meeting reports all came up short. A calendar meeting that ended with nothing logged is marked held when:

- recording: someone from their side spoke on tl;dv's recording of it (the row pairs with it, as ``recordings.pair`` decides);
- notes: a notetaker's notes show someone from their side on the call (``attendance`` reads them once);
- stage_move: its deal moved on to a later stage within three days of it;
- email: someone on our side emailed one of their attendees within a day of it, with a subject that reads like a
  follow-up (it names the meeting or the account, or says recap, next steps, thanks), not an invite or "sorry we missed".

A transcript alone proves nothing, as we can talk with nobody else there. So when only our people spoke on the recording the
meeting is marked a no-show instead, and when the notes suggest nobody from their side joined it's left for the rep. Either way
a stage move or an email doesn't then make it held. Meetings from before this rule shipped aren't marked no-shows and their notes
aren't read: ``attendance.recheck_recordings`` goes back over those, when someone asks.

Only meetings with nothing logged and no outcome source are touched, and a rep's edit sets the source to "manual", so the
job never overrides a rep, even one who cleared an outcome it set. Internal meetings are left alone.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Text, column, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.vocabulary import Stages, load_stages
from gtm.modules.meetings import attendance, recordings, repo
from gtm.platform.domains import is_internal_address

LOOKBACK = timedelta(days=14)
MOVED_WITHIN = timedelta(days=3)
EMAILED_WITHIN = timedelta(days=1)
SOURCES = ("recording", "notes", "stage_move", "email", attendance.NO_CLIENT)
NOTES_READ_PER_RUN = 25
AUTOMATIC = ("instantly", "sequence")
NOT_HELD = re.compile(r"invitation|accepted:|declined|cancel|reschedul|missed|no[- ]show|couldn.?t make|could not make|sorry we", re.I)
FOLLOW_UP = re.compile(r"\b(recap|next steps|minutes|mom|great (speaking|talking|meeting|chatting)|thanks?( you)? for|follow[- ]?up|following up|as discussed|proposal)\b", re.I)
# Words in nearly every meeting title, so sharing one says nothing about which meeting an email follows.
COMMON = frozenset("beacon meeting call demo intro introduction sync discussion with and the for deep dive connect catch quick chat session review update weekly".split())

_moves = table("deal_stage_history", column("deal_id", UUID), column("from_stage"), column("to_stage"), column("changed_at"))
_emails = table("activities", column("type"), column("source"), column("created_at"), column("email_from"), column("email_to", Text),
                column("email_cc", Text), column("email_subject"))  # fmt: skip


def _words(*texts: str | None) -> set[str]:
    return {w for text in texts for w in re.findall(r"[a-z0-9]{4,}", (text or "").lower()) if w not in COMMON}


def follows_up(subject: str | None, row: Any) -> bool:
    """A subject that reads like the follow-up to this meeting, not an invite, a decline or a "sorry we missed you"."""
    subject = subject or ""
    if NOT_HELD.search(subject):
        return False
    return bool(FOLLOW_UP.search(subject) or _words(subject) & _words(row.title, row.account_name))


def _moved_on(row: Any, moves: list[Any], stages: Stages) -> bool:
    return any(
        move.deal_id == row.deal_id and row.scheduled_at <= move.changed_at <= row.scheduled_at + MOVED_WITHIN
        and stages.rank(move.to_stage) >= 0 and stages.rank(move.to_stage) > stages.rank(move.from_stage)
        for move in moves
    )  # fmt: skip


def _ours(sender: str | None, internal: set[str]) -> bool:
    return is_internal_address(sender, internal)


async def evidence(session: AsyncSession, now: datetime) -> dict[uuid.UUID, str]:
    """Each meeting that ended with nothing logged in the last two weeks and shows what happened, with what shows it."""
    m = repo.meetings
    since = now - LOOKBACK - recordings.WINDOW
    rows = (await session.execute(repo.base_query().where(m.c.scheduled_at >= since, m.c.scheduled_at < now))).all()
    open_ = [
        r for r in rows
        if not recordings.is_recording(r) and (r.status or "scheduled") == "scheduled" and r.outcome_source is None
        and not r.is_internal and now - LOOKBACK <= r.scheduled_at < now - repo.IN_PROGRESS
    ]  # fmt: skip
    if not open_:
        return {}
    internal = await repo.internal_domains(session)
    found: dict[uuid.UUID, str] = {}

    paired = recordings.pair(rows, internal)
    by_id = {r.id: r for r in rows}
    reads = attendance.Reads(NOTES_READ_PER_RUN)
    judged_from = await repo.judged_from(session)
    ruled_out: set[uuid.UUID] = set()
    for row in open_:
        twin = by_id.get(paired[row.id]) if row.id in paired else None
        new = row.scheduled_at >= judged_from
        verdict = await attendance.for_meeting(session, row, twin, internal, reads=reads if new else None)
        if verdict.joined == attendance.YES and verdict.source:
            found[row.id] = verdict.source
        elif verdict.joined == attendance.NO:
            ruled_out.add(row.id)
            if new and verdict.source == attendance.FROM_RECORDING:
                found[row.id] = attendance.NO_CLIENT

    deal_ids = {r.deal_id for r in open_ if r.deal_id and r.id not in found and r.id not in ruled_out}
    if deal_ids:
        stages = await load_stages(session)
        moves = (await session.execute(select(_moves).where(_moves.c.deal_id.in_(deal_ids), _moves.c.changed_at >= since))).all()
        for row in open_:
            if row.id not in found and row.id not in ruled_out and row.deal_id and _moved_on(row, moves, stages):
                found[row.id] = "stage_move"

    waiting = {row.id: recordings.theirs(row, internal) for row in open_ if row.id not in found and row.id not in ruled_out}
    addresses = set().union(*waiting.values()) if waiting else set()
    if addresses:
        e = _emails
        recipients = func.lower(func.concat(e.c.email_to, ",", e.c.email_cc))
        sent = (
            await session.execute(
                select(e).where(e.c.type == "email", e.c.created_at > now - LOOKBACK, e.c.created_at <= now,
                                func.coalesce(e.c.source, "").not_in(AUTOMATIC), or_(*(recipients.contains(a) for a in addresses)))
            )
        ).all()  # fmt: skip
        for row in open_:
            theirs = waiting.get(row.id)
            if theirs and any(
                row.scheduled_at < email.created_at <= row.scheduled_at + EMAILED_WITHIN and _ours(email.email_from, internal)
                and any(a in f"{email.email_to},{email.email_cc}".lower() for a in theirs) and follows_up(email.email_subject, row)
                for email in sent
            ):  # fmt: skip
                found[row.id] = "email"
    return found


async def mark_held(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Mark them held, by what shows it; the caller commits. Re-checks that nothing was logged since, so a rep wins a race."""
    found = await evidence(session, now)
    m = repo.meetings
    marked = {}
    for source in SOURCES:
        ids = [meeting_id for meeting_id, why in found.items() if why == source]
        if ids:
            result = await session.execute(
                update(m).where(m.c.id.in_(ids), repo.is_open(), m.c.outcome_source.is_(None))
                .values(status="no_show" if source == attendance.NO_CLIENT else "completed", outcome_source=source, updated_at=now)
            )  # fmt: skip
            marked[source] = result.rowcount or 0
    return marked
