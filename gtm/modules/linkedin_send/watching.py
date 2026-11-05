"""Watchtower 0.3.9 doesn't send: the rep pastes and clicks, and it confirms from their own screen (Rakesh, 5 Nov).

Three things it reports, each matched only to a person already in the CRM and by their LinkedIn address; everyone else is dropped before
anything is written and only counted:

* observed: the Pending flip on the rep's profile tab, a confirmed Mark sent for that rep's open connect step.
* sweep-sent: the rep's Sent invitations page. Presence means pending, so confirm; absence proves nothing.
* monitor: the rep's own 1:1 conversations. Where the person is a prospect, the conversation's address is kept so Open link lands in it, and
  a message the rep sent since opening it clears the open message step. Message text is never stored or logged, matched or not.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import backfill, confirmations, labels, queue, settings as send_settings, verify
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorResult, ObservedBody, ObservedResult, SweepBody, SweepResult
from gtm.modules.outreach import delivery, fit_hold, linkedin_touch
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.watchtower.matching import contacts_by_person, person_key, when

_d = OutreachDraftRecord
OPEN_STATES = ("checking", "draft", "held", "approved")
CHANNELS = {"connect": ("linkedin_connect",), "message": ("linkedin_message", "reply_linkedin")}
_THREAD = re.compile(r"^https://www\.linkedin\.com/messaging/thread/[A-Za-z0-9_=%+-]{3,200}/?$")
SEEN_PENDING = "Sent on LinkedIn, seen pending by Watchtower"


async def heard(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> LinkedInSendRepRecord:
    """Any call from the rep's Watchtower: it's running."""
    rep = await send_settings.rep_of(session, rep_id)
    rep.watchtower_seen_at = now
    return rep


async def confirm_step(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, source: str, seen: datetime, now: datetime) -> bool:
    """The rep's earliest open connect or message step with this person is done, as if they'd pressed Mark sent and Watchtower had found it."""
    draft = await session.scalar(
        select(_d).join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id)
        .where(_d.contact_id == contact_id, _d.channel.in_(CHANNELS[kind]), _d.status.in_(OPEN_STATES), EnrollmentRecord.sender_id == rep_id)
        .order_by(_d.step_index.asc().nulls_last(), _d.created_at).limit(1).with_for_update(of=_d)
    )  # fmt: skip
    if draft is None or await fit_hold.note_of(session, draft.enrollment_id):
        return False  # Nothing open, or held for Not a fit or a rejection: nothing goes to them.
    check = await session.scalar(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING).limit(1))
    if check is not None:
        await verify.confirm(session, check, draft, rep_id, seen, now, source)
        return True
    await queue.cancel_for_draft(session, draft.id, now)
    await linkedin_touch.record_sent(session, draft, rep_id, seen, via="watchtower", content=SEEN_PENDING if kind == "connect" else verify.SEEN_TEXT, extra={"marked": source})
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
    draft.linkedin_confirmed_at = now
    confirmations.add(session, rep_id, contact_id, kind, source, now)
    return True


async def observed(session: AsyncSession, rep_id: uuid.UUID, body: ObservedBody, now: datetime) -> ObservedResult:
    await heard(session, rep_id, now)
    keys = {key for event in body.events if event.kind == "connect_pending" and (key := person_key(event.linkedin_url))}
    people = await contacts_by_person(session, keys)
    result = ObservedResult(received=len(body.events))
    for event in body.events:
        hit = people.get(person_key(event.linkedin_url) or "") if event.kind == "connect_pending" else None
        if hit is None:
            result.ignored += 1
        elif await confirm_step(session, rep_id, hit.id, "connect", "observed", when(event.observed_at, now), now):
            result.confirmed += 1
    await session.commit()
    return result


async def sweep(session: AsyncSession, rep_id: uuid.UUID, body: SweepBody, now: datetime) -> SweepResult:
    """Only the time and the counts are kept of the list itself."""
    rep = await heard(session, rep_id, now)
    read_at = when(body.read_at, now)
    rep.sweep_last_at, rep.sweep_total, rep.sweep_read_count, rep.sweep_received = read_at, body.total, body.read_count, len(body.invites)
    people = await contacts_by_person(session, {key for invite in body.invites if (key := person_key(invite.linkedin_url))})
    result = SweepResult(received=len(body.invites))
    for invite in body.invites:
        hit = people.get(person_key(invite.linkedin_url) or "")
        if hit is None:
            result.ignored += 1
        elif await confirm_step(session, rep_id, hit.id, "connect", "sweep", read_at, now):
            result.confirmed += 1
        else:
            # Pending on LinkedIn, and the CRM has no open step for it: the rep sent it by hand. A touch on the day it was sent, once.
            day = (read_at - timedelta(days=invite.sent_days_ago)).date() if invite.sent_days_ago is not None else None
            await backfill.touch(session, rep, hit.id, "connect", day, backfill.key_of(rep_id, hit.id, "invite", None), now)
            result.ignored += 1
    await session.commit()
    return result


async def monitor(session: AsyncSession, rep_id: uuid.UUID, body: MonitorBody, now: datetime) -> MonitorResult:
    rep = await heard(session, rep_id, now)
    rep.monitor_last_at = now
    rep.monitor_conversations = (rep.monitor_conversations or 0) + len(body.conversations)
    people = await contacts_by_person(session, {key for conversation in body.conversations if (key := person_key(conversation.person_url))})
    result = MonitorResult(received=len(body.conversations))
    for conversation in body.conversations:
        hit = people.get(person_key(conversation.person_url) or "")
        if hit is None:
            result.dropped += 1  # Not a prospect: nothing of it is written, kept or logged.
            continue
        result.matched += 1
        rep.monitor_matched = (rep.monitor_matched or 0) + 1
        contact = await session.get(ProspectRecord, hit.id)
        if contact is not None and conversation.thread_url and _THREAD.match(conversation.thread_url.strip()):
            contact.linkedin_thread_url, contact.linkedin_thread_rep_id = conversation.thread_url.strip(), rep_id
        if any((text or "").strip() for text in conversation.new_sent) and await confirm_step(session, rep_id, hit.id, "message", "monitor", when(conversation.observed_at, now), now):
            result.cleared += 1
        # What the rep sent by hand: a touch on the day each label gives, once however often it is read. The text is only hashed.
        seen = when(conversation.observed_at, now)
        for message in conversation.messages:
            if (message.direction or "").lower() == "sent" and (message.text or "").strip():
                key = backfill.key_of(rep_id, hit.id, "sent", message.sent_label, message.text)
                await backfill.touch(session, rep, hit.id, "message", labels.day_of(message.sent_label, seen), key, now)
    await session.commit()
    return result
