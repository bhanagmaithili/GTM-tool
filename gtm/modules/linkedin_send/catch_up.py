"""The rep's LinkedIn catch-up with Watchtower 0.3.9 (Rakesh, 5 Nov): what its reads have brought in, and the steps still open once it has read, with
the two things a rep can do about each: say they sent it, or put it back.

Counts and the rep's own steps only: no message text and no unmatched person.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import queue, versions, verify
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.outreach import delivery, fit_hold, linkedin_touch
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import UtcDatetime

_d = OutreachDraftRecord
MONITOR_ON_FOR = timedelta(days=3)
Reason = Literal["marked_sent_not_seen", "opened_not_seen", "approved_not_sent"]
BY_WORD = "Marked sent by {name}; not seen by Watchtower"


class LinkedinCatchUp(BaseModel):
    reported: bool = Field(description="Their Watchtower has called the CRM at least once. False: show the catching-up empty state.")
    version: str | None = None
    min_version: str = versions.READ_ONLY_MIN
    running: bool = Field(description="0.3.9 or later and heard from in the last 3 days.")
    monitor_on: bool = Field(description="Its message monitor reported in the last 3 days.")
    monitor_last_at: UtcDatetime | None = None
    invitations_received: int = Field(0, description="Invitations on its last Sent invitations read.")
    invitations_last_at: UtcDatetime | None = None
    invitations_matched: int = Field(0, description="Of those, prospects (by address, or by name and company).")
    invitations_dropped: int = Field(0, description="The rest: dropped, not stored.")
    connections_received: int = Field(0, description="People on its last Connections read.")
    connections_matched: int = Field(0, description="Of those, prospects: each is marked connected.")
    connections_dropped: int = Field(0, description="The rest: dropped, not stored.")
    connections_last_at: UtcDatetime | None = None
    conversations_received: int = Field(0, description="Conversations it has sent, in all.")
    conversations_matched: int = Field(0, description="Of those, with someone in the CRM: the rest were dropped, not stored.")
    conversations_dropped: int = Field(0, description="Conversations with anyone who isn't a prospect: dropped before anything was written.")
    conversations_last_at: UtcDatetime | None = None
    backfilled: int = Field(0, description="Touches added to prospects from what they did on LinkedIn outside the CRM.")


class OpenStep(BaseModel):
    step_id: uuid.UUID = Field(description="The draft's id.")
    contact_id: uuid.UUID
    name: str
    channel: Literal["connect", "message"]
    approved_at: UtcDatetime | None
    sent_at: UtcDatetime | None
    since: UtcDatetime | None = Field(description="When it started waiting: the click, or Mark sent, or its approval.")
    reason: Reason = Field(description="marked_sent_not_seen: they pressed Mark sent and Watchtower hasn't seen it. opened_not_seen: they pressed Open link and it hasn't. approved_not_sent: approved, never opened.")


class OpenSteps(BaseModel):
    items: list[OpenStep]


async def status(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> LinkedinCatchUp:
    rep = await session.get(LinkedInSendRepRecord, rep_id)
    if rep is None or rep.watchtower_seen_at is None:
        return LinkedinCatchUp(reported=False, running=False, monitor_on=False)
    client = rep.watchtower_version or rep.last_client
    return LinkedinCatchUp(
        reported=True, version=versions.number_of(client), running=versions.running_read_only(rep.watchtower_seen_at, client, now),
        monitor_on=rep.monitor_last_at is not None and now - rep.monitor_last_at <= MONITOR_ON_FOR, monitor_last_at=rep.monitor_last_at,
        invitations_received=rep.sweep_received or 0, invitations_last_at=rep.sweep_last_at, invitations_matched=rep.sweep_matched or 0, invitations_dropped=rep.sweep_dropped or 0,
        connections_received=rep.connections_received or 0, connections_matched=rep.connections_matched or 0, connections_dropped=rep.connections_dropped or 0, connections_last_at=rep.connections_last_at,
        conversations_received=rep.monitor_conversations or 0, conversations_matched=rep.monitor_matched or 0, conversations_dropped=rep.monitor_dropped or 0, conversations_last_at=rep.monitor_last_at, backfilled=rep.backfilled or 0,
    )  # fmt: skip


def _reason(draft: OutreachDraftRecord) -> Reason:
    if draft.status == verify.CHECKING:
        return "marked_sent_not_seen"
    return "opened_not_seen" if draft.linkedin_clicked_at else "approved_not_sent"


async def open_steps(session: AsyncSession, rep_id: uuid.UUID) -> OpenSteps:
    """The rep's LinkedIn steps that Watchtower hasn't confirmed: marked sent, opened, or approved and not yet sent."""
    rows = (await session.execute(
        select(_d, ProspectRecord.first_name, ProspectRecord.last_name).join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id).join(ProspectRecord, ProspectRecord.id == _d.contact_id)
        .where(EnrollmentRecord.sender_id == rep_id, _d.channel.in_(("linkedin_connect", "linkedin_message")), _d.linkedin_confirmed_at.is_(None),
               or_(_d.status == verify.CHECKING, _d.status == "approved", _d.linkedin_clicked_at.is_not(None) & _d.status.in_(("draft", "held", "approved"))))
        .order_by(_d.created_at)
    )).all()  # fmt: skip
    held = await fit_hold.notes_for(session, {row[0].enrollment_id for row in rows})
    return OpenSteps(items=[
        OpenStep(
            step_id=draft.id, contact_id=draft.contact_id, name=f"{first or ''} {last or ''}".strip() or "Someone", channel="connect" if draft.channel == "linkedin_connect" else "message",
            approved_at=draft.approved_at, sent_at=draft.sent_at, since=draft.linkedin_clicked_at if draft.status != verify.CHECKING else draft.updated_at, reason=_reason(draft),
        )
        for draft, first, last in rows if draft.enrollment_id not in held
    ])  # fmt: skip


async def _mine(session: AsyncSession, rep_id: uuid.UUID, step_id: uuid.UUID) -> OutreachDraftRecord:
    draft = await session.get(_d, step_id, with_for_update=True)
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id) if draft is not None else None
    if draft is None or enrollment is None or enrollment.sender_id != rep_id or draft.channel not in LINKEDIN_CHANNELS:
        raise NotFound("That isn't one of your LinkedIn steps.")
    if draft.status in ("sent", "skipped", "discarded") or draft.linkedin_confirmed_at is not None:
        raise Unprocessable("It's already done.")
    return draft


async def mark_sent(session: AsyncSession, rep_id: uuid.UUID, step_id: uuid.UUID, name: str, now: datetime) -> None:
    """The rep says they sent it: done on their word, logged honestly, and the campaign moves on."""
    draft = await _mine(session, rep_id, step_id)
    if await fit_hold.note_of(session, draft.enrollment_id):
        raise Unprocessable("This one is held, so nothing goes to them.")
    check = await session.scalar(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING).limit(1))
    if check is not None:
        check.status, check.resolved_at = verify.UNCHECKED, now
    await queue.cancel_for_draft(session, draft.id, now)
    await linkedin_touch.record_sent(session, draft, rep_id, now, content=BY_WORD.format(name=name), extra={"marked": verify.UNCHECKED})
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
    await session.commit()


async def redo(session: AsyncSession, rep_id: uuid.UUID, step_id: uuid.UUID, now: datetime) -> None:
    """Put it back as it was before Mark sent or Open link, to do again."""
    draft = await _mine(session, rep_id, step_id)
    check = await session.scalar(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING).limit(1))
    if check is not None:
        check.status, check.resolved_at = "redo", now
        draft.status = check.prev_status
    draft.linkedin_clicked_at, draft.send_note, draft.updated_at = None, None, now
    await session.commit()
