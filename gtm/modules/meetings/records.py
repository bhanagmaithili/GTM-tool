"""A record's meetings (an account's, a deal's or a prospect's): what's coming up and what happened, each call once.

A recorded call shows as its calendar meeting with the recording's insights: who was invited and who actually spoke,
tl;dv's notes and the call's summary, the next steps, and the result. The result is the outcome a rep logged, or what the
recording showed: held if someone from their side spoke, a no-show if only our people did. Internal meetings, and meetings with three or more outside companies (board
meetings, events), stay off records.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Text, cast, column, func, or_, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.mailboxes import privacy
from gtm.modules.meetings import recordings, repo
from gtm.modules.meetings.schemas import MeetingAccount, MeetingAttendee, MeetingDeal, Speaker
from gtm.modules.research.models import ResearchBrief
from gtm.platform.account_check import Account
from gtm.platform.types import UtcDatetime
from gtm.platform import workspace

PAST = 20
SCANNED = 300  # a record's meetings read, newest first, before pairing
_deals = workspace.table("deals", column("id", UUID), column("company_id", UUID), column("deleted_at"))


class RecordMeeting(BaseModel):
    id: uuid.UUID = Field(description="The meeting to open: the calendar meeting when the call has a recording too.")
    recording_id: uuid.UUID | None = Field(description="The tl;dv recording of the call, if it was recorded.")
    title: str
    scheduled_at: UtcDatetime | None
    type: str | None
    status: str = Field(description='The outcome logged ("scheduled" when none); a recording someone from their side spoke on counts as held, and one with only our people as a no-show.')
    duration_minutes: int | None
    account: MeetingAccount | None
    deal: MeetingDeal | None
    attendees: list[MeetingAttendee] = Field(description="Everyone on either invite, theirs first.")
    speakers: list[Speaker] = Field(description="Who talked and for how long, from the transcript; empty when it wasn't recorded.")
    summary: str | None = Field(description="The call in a few sentences, as the recording's sync wrote it.")
    notes: str | None = Field(description="tl;dv's own notes, markdown.")
    next_steps: list[str]
    recording_page: str | None = Field(description="The recording's page on tl;dv.")
    prepared: bool = Field(description="A meeting prep is ready for it.")


class RecordMeetings(BaseModel):
    upcoming: list[RecordMeeting] = Field(description="Soonest first.")
    past: list[RecordMeeting] = Field(description="Newest first, at most 20.")


def account_scope(account_id: uuid.UUID):
    live = select(_deals.c.id).where(_deals.c.company_id == account_id, _deals.c.deleted_at.is_(None))
    return or_(repo.meetings.c.company_id == account_id, repo.meetings.c.deal_id.in_(live))


def deal_scope(deal_id: uuid.UUID):
    return repo.meetings.c.deal_id == deal_id


def prospect_scope(prospect_id: uuid.UUID, email: str | None, meetings: Any = repo.meetings):
    """Meetings they were invited to: by the prospect the invite matched, or by their email."""
    found = [meetings.c.attendees.contains([{"contact_id": str(prospect_id)}])]
    if email and email.strip():
        found.append(func.lower(cast(meetings.c.attendees, Text)).contains(f'"{email.strip().lower()}"'))
    return or_(*found)


def _text(value: str | None, title: str | None) -> str | None:
    text = (value or "").strip()
    return text if text and text != (title or "").strip() else None  # the sync falls back to the title when it has no summary


async def for_record(session: AsyncSession, scope: Any, now: datetime, account: Account | None = None, viewer: uuid.UUID | None = None) -> RecordMeetings:
    """With ``account``, only the meetings that belong to it: a meeting a sync linked to the wrong record stays in the data.
    Only the meetings that are clearly an account's, or the ``viewer`` is in (gtm.modules.mailboxes.privacy)."""
    m = repo.meetings
    seen = privacy.meetings_seen(m, await privacy.viewer(session, viewer))
    query = repo.base_query().where(scope, seen, m.c.is_internal.is_not(True)).order_by(m.c.scheduled_at.desc().nulls_last(), m.c.id).limit(SCANNED)
    internal = await repo.internal_domains(session)
    rows = [row for row in (await session.execute(query)).all() if recordings.outside_companies(row, internal) < 3
            and (account is None or account.meeting_belongs(row.attendees, row.manually_linked))]  # fmt: skip
    twins = recordings.pair(rows, internal)
    by_id = {row.id: row for row in rows}
    lookup = await repo.prospect_lookup(session, rows)
    ids = [row.id for row in rows]
    prepared = set((await session.scalars(
        select(ResearchBrief.meeting_id).where(ResearchBrief.kind == "meeting", ResearchBrief.status == "ready", ResearchBrief.meeting_id.in_(ids))
    )).all()) if ids else set()  # fmt: skip

    upcoming, past = [], []
    for row in rows:
        if recordings.is_recording(row) and row.id in twins:
            continue  # shown as the calendar meeting it recorded
        recorded = by_id[twins[row.id]] if row.id in twins else row if recordings.is_recording(row) else None
        recording = recordings.recording_of(recorded) if recorded else None
        attendees = repo.attendees_of(row, internal, lookup)
        if recorded is not None and recorded is not row:
            attendees = recordings.merge_attendees(attendees, repo.attendees_of(recorded, internal, lookup))
        status = row.status or "scheduled"
        if status == "scheduled" and recorded is not None and recorded.status in ("completed", "no_show"):
            status = recorded.status
        both = [row, recorded] if recorded is not None and recorded is not row else [row]
        account = next((MeetingAccount(id=r.company_id, name=r.account_name, domain=r.account_domain) for r in both if r.company_id and r.account_name), None)
        deal = next((MeetingDeal(id=r.deal_id, name=r.deal_name, stage=r.deal_stage) for r in both if r.deal_id and r.deal_name), None)
        item = RecordMeeting(
            id=row.id, recording_id=recorded.id if recorded else None, title=next((r.title for r in both if r.title), "Untitled meeting"),
            scheduled_at=row.scheduled_at, type=next((r.meeting_type for r in both if r.meeting_type), None), status=status,
            duration_minutes=recordings.minutes(recording), account=account, deal=deal,
            attendees=attendees, speakers=await recordings.speakers(session, recording, attendees),
            summary=(_text(recorded.ai_summary, recorded.title) if recorded else None) or _text(row.ai_summary, row.title),
            notes=recordings.notes(recording), next_steps=recordings.next_steps(recorded or row, recording),
            recording_page=(recorded.meeting_url or None) if recorded else None,
            prepared=row.id in prepared or bool(recorded and recorded.id in prepared),
        )  # fmt: skip
        is_ahead = status == "scheduled" and row.scheduled_at is not None and row.scheduled_at >= now - repo.IN_PROGRESS
        (upcoming if is_ahead else past).append(item)
    upcoming.sort(key=lambda item: item.scheduled_at or now)
    return RecordMeetings(upcoming=upcoming, past=past[:PAST])
