"""tl;dv recordings, read for people: which calendar meeting a recording is of, who spoke and for how long, and tl;dv's notes.

tl;dv writes its own ``meetings`` row for a call the calendar already has, so one call is often two rows. ``pair`` matches
them (the same account, or someone from their side on both invites, within half an hour of each other) so each call shows
once: as the calendar meeting, which holds the prep, with the recording's insights on it. Who spoke comes straight from the
transcript's timings, and the notes are tl;dv's own; nothing here calls an AI.
"""
from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.meetings import repo
from gtm.modules.meetings.schemas import MeetingAttendee, Speaker
from gtm.platform.domains import is_internal_address
from gtm.platform.identity import UserRecord

WINDOW = timedelta(minutes=30)

def recording_of(row: Any) -> dict[str, Any] | None:
    """What the tl;dv sync stored: the meeting, its transcript, tl;dv's notes and highlights, and the sync's analysis."""
    data = row.research_data if isinstance(row.research_data, dict) else {}
    return data["tldv"] if isinstance(data.get("tldv"), dict) else None


def is_recording(row: Any) -> bool:
    return (row.external_source or "") == "tldv"


def theirs(row: Any, internal: set[str]) -> set[str]:
    """Their side's addresses on the invite: everyone outside our own domains."""
    emails = set()
    for attendee in row.attendees if isinstance(row.attendees, list) else []:
        email = str(attendee.get("email") or "").strip().lower() if isinstance(attendee, dict) else ""
        if "@" in email and not is_internal_address(email, internal):
            emails.add(email)
    return emails


def outside_companies(row: Any, internal: set[str]) -> int:
    return len({email.split("@", 1)[1] for email in theirs(row, internal)})


def pair(rows: list[Any], internal: set[str]) -> dict[uuid.UUID, uuid.UUID]:
    """Recordings matched to the calendar meetings they recorded, both ways round; the closest in time wins."""
    recordings = [row for row in rows if is_recording(row) and row.scheduled_at]
    calendar = [row for row in rows if not is_recording(row) and row.scheduled_at]
    candidates = []
    for recorded in recordings:
        for booked in calendar:
            gap = abs(recorded.scheduled_at - booked.scheduled_at)
            same_account = recorded.company_id is not None and recorded.company_id == booked.company_id
            if gap <= WINDOW and (same_account or theirs(recorded, internal) & theirs(booked, internal)):
                candidates.append((gap, str(recorded.id), str(booked.id), recorded.id, booked.id))
    paired: dict[uuid.UUID, uuid.UUID] = {}
    for *_order, recorded_id, booked_id in sorted(candidates):
        if recorded_id not in paired and booked_id not in paired:
            paired[recorded_id], paired[booked_id] = booked_id, recorded_id
    return paired


async def twin_of(session: AsyncSession, row: Any, internal: set[str]) -> Any | None:
    """The other row for this call, if there is one: the recording of a calendar meeting, or the calendar meeting a recording is of."""
    if not row.scheduled_at:
        return None
    m = repo.meetings
    other = m.c.external_source.is_distinct_from("tldv") if is_recording(row) else m.c.external_source == "tldv"
    near = and_(m.c.scheduled_at >= row.scheduled_at - WINDOW, m.c.scheduled_at <= row.scheduled_at + WINDOW)
    found = (await session.execute(repo.base_query().where(near, other, m.c.id != row.id))).all()
    match = pair([row, *found], internal).get(row.id)
    return next((candidate for candidate in found if candidate.id == match), None)


def merge_attendees(first: list[MeetingAttendee], second: list[MeetingAttendee]) -> list[MeetingAttendee]:
    """Both invites' people once each (the entry that knows the prospect kept), theirs first."""
    people: dict[str, MeetingAttendee] = {}
    for attendee in [*first, *second]:
        key = (attendee.email or attendee.name or "").strip().lower()
        if key and (key not in people or (attendee.prospect_id and not people[key].prospect_id)):
            people[key] = attendee
    return sorted(people.values(), key=lambda a: a.internal)


def _name_key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", name.lower()).split())


async def speakers(session: AsyncSession, recording: dict[str, Any] | None, attendees: list[MeetingAttendee]) -> list[Speaker]:
    """Who talked and for how long, from the transcript's timings, matched to the invite (and to our team by name)."""
    segments = ((recording or {}).get("transcript") or {}).get("data") if isinstance((recording or {}).get("transcript"), dict) else None
    if not isinstance(segments, list):
        return []
    talked: dict[str, float] = {}
    for segment in segments:
        if not isinstance(segment, dict) or not str(segment.get("speaker") or "").strip():
            continue
        try:
            seconds = float(segment["endTime"]) - float(segment["startTime"])
        except (KeyError, TypeError, ValueError):
            continue
        if seconds > 0:
            name = " ".join(str(segment["speaker"]).split())
            talked[name] = talked.get(name, 0.0) + seconds
    total = sum(talked.values())
    if not total:
        return []
    known: dict[str, MeetingAttendee] = {}
    for attendee in attendees:
        for label in (attendee.name, (attendee.email or "").split("@")[0].replace(".", " ")):
            if label and _name_key(label):
                known.setdefault(_name_key(label), attendee)
    by_first: dict[str, dict[int, MeetingAttendee]] = {}  # a first name, when only one person on the invite has it
    for key, attendee in known.items():
        by_first.setdefault(key.split()[0], {})[id(attendee)] = attendee
    team = {_name_key(name) for name in (await session.scalars(select(UserRecord.name).where(func.length(UserRecord.name) > 0))).all() if name}
    found = []
    for name, seconds in sorted(talked.items(), key=lambda item: -item[1]):
        key = _name_key(name)
        same_first = by_first.get(key.split()[0], {}) if key else {}
        match = known.get(key) or (next(iter(same_first.values())) if len(same_first) == 1 else None)
        internal = match.internal if match else (True if key in team else None)
        found.append(Speaker(name=name, internal=internal, prospect_id=match.prospect_id if match else None, seconds=round(seconds),
                             share=round(seconds / total, 3)))  # fmt: skip
    return found


def notes(recording: dict[str, Any] | None) -> str | None:
    """tl;dv's own notes as markdown: its notes endpoint's text, else (for calls synced before it) the highlights by topic."""
    if not recording:
        return None
    written = recording.get("notes") if isinstance(recording.get("notes"), dict) else {}
    if str(written.get("markdownContent") or "").strip():
        return str(written["markdownContent"]).strip()
    lines = []
    highlights = (recording.get("highlights") or {}).get("data") if isinstance(recording.get("highlights"), dict) else None
    for item in highlights if isinstance(highlights, list) else []:
        topic = item.get("topic") if isinstance(item, dict) and isinstance(item.get("topic"), dict) else {}
        title, summary = str(topic.get("title") or "").strip(), str(topic.get("summary") or "").strip()
        text = str(item.get("text") or "").strip() if isinstance(item, dict) else ""
        line = f"**{title}**: {summary}" if title and summary else title or text
        if line and f"- {line}" not in lines:
            lines.append(f"- {line}")
    return "\n".join(lines) or None


def minutes(recording: dict[str, Any] | None) -> int | None:
    meeting = (recording or {}).get("meeting") if isinstance((recording or {}).get("meeting"), dict) else {}
    seconds = meeting.get("duration") if isinstance(meeting, dict) else None
    return max(1, round(float(seconds) / 60)) if isinstance(seconds, (int, float)) and seconds > 0 else None


def next_steps(row: Any, recording: dict[str, Any] | None) -> list[str]:
    """The next steps the sync took from the call (one per line on the meeting), else its action items."""
    steps = [line.strip(" -•\t") for line in (row.next_steps or "").splitlines() if line.strip(" -•\t")]
    if not steps and recording and isinstance(recording.get("action_items"), list):
        steps = [str(item).strip() for item in recording["action_items"] if str(item).strip()]
    return list(dict.fromkeys(steps))[:6]
