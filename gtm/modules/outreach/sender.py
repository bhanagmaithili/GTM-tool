"""Approved emails going out (spec 22.3): placing each on an inbox, then each minute taking one per inbox whose gap has passed.

Every limit is checked again at the moment an email is taken, under a lock on its inbox: the warm-up gate and ramp, the day's cap, the
gap, the person's window, the stop rules and whether their address is still good. Once Gmail has it, nothing sends it again, whatever
fails after that.
"""
from __future__ import annotations

import logging
import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, build_raw
from gtm.integrations.google_workspace import GoogleError
from gtm.modules.outreach import draft_check, inbox_health, inbox_limits as limits, own_mailbox
from gtm.modules.outreach import touches
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import BOUNCE_HOLD, CLAIM_STALE_MINUTES, ELSEWHERE_HOLD, EMAIL_CHANNELS, GRADE_HOLD, INBOX_ACTIVE, INBOX_WARMING, MAX_LINKS, MAX_SEND_ATTEMPTS, REPLY_EMAIL, SEND_GAP_MINUTES, link_count
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules, sending, timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, may_reach

logger = logging.getLogger(__name__)
_d = OutreachDraftRecord
_e = EnrollmentRecord
_i = OutreachInboxRecord
PERSONAL = "personal"
NO_INBOX = "No outreach inbox can send yet. Connect one in Settings → My outreach inboxes, or wait for its warm-up to finish."
WARMING = "This inbox is still warming up, so the CRM won't send from it yet. You can send this by hand from it, but too much too soon can hurt its reputation."
INBOX_DOWN = "The inbox that's been emailing them can't send right now, and follow-ups stay on one inbox. It waits until that inbox is back."
FULL = "Tomorrow (capacity)"
# The middle of the gap, for the time shown on a card. The real gap is chosen as each email goes.
_AVERAGE_GAP = timedelta(minutes=sum(SEND_GAP_MINUTES) / 2)


@dataclass
class SendJob:
    draft_id: uuid.UUID
    # None: it goes from the rep's own mailbox (own_mailbox).
    inbox_id: uuid.UUID | None
    run_id: uuid.UUID | None
    contact_id: uuid.UUID
    sender_id: uuid.UUID | None
    to: str
    from_email: str
    from_name: str | None
    subject: str
    body: str
    in_reply_to: str | None = None
    references: str | None = None
    thread_id: str | None = None
    counted_on: Any = None
    # Set once Gmail has it: from then on a failure never sends it again.
    delivered: dict[str, str | None] | None = None


async def last_sent(session: AsyncSession, enrollment_id: uuid.UUID) -> OutreachDraftRecord | None:
    return await session.scalar(select(_d).where(_d.enrollment_id == enrollment_id, _d.channel == "email", _d.sent_at.is_not(None), _d.gmail_thread_id.is_not(None)).order_by(_d.sent_at.desc()).limit(1))


async def sticky_inbox(session: AsyncSession, contact_id: uuid.UUID) -> uuid.UUID | None:
    """The inbox this person has already heard from. All their later emails go from it (spec 22.3)."""
    return await session.scalar(select(_d.outreach_inbox_id).where(_d.contact_id == contact_id, _d.channel == "email", _d.outreach_inbox_id.is_not(None), _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(1))


def _inbox_it_answers(draft: OutreachDraftRecord) -> uuid.UUID | None:
    found = ((draft.inputs or {}).get("answers") or {}).get("inbox_id") if draft.channel == REPLY_EMAIL else None
    return uuid.UUID(found) if found else None


def subject_of_answer(draft: OutreachDraftRecord) -> str:
    original = str(((draft.inputs or {}).get("answers") or {}).get("subject") or "").strip()
    return original if original.lower().startswith("re:") else f"Re: {original}"


def _wait(draft: OutreachDraftRecord, note: str, now: datetime, *, full: bool = False, until: datetime | None = None) -> None:
    draft.capacity_wait, draft.send_note, draft.scheduled_for, draft.updated_at = full, note, until, now


async def _expire_claims(session: AsyncSession, now: datetime) -> int:
    """A worker took it and never said what happened. It may have gone, so it's never sent again by itself: the rep looks."""
    stale = (await session.scalars(select(_d).where(_d.status == "scheduled", _d.claimed_at.is_not(None), _d.claimed_at < now - timedelta(minutes=CLAIM_STALE_MINUTES)).with_for_update(skip_locked=True))).all()
    for draft in stale:
        inbox = await session.get(_i, draft.outreach_inbox_id) if draft.outreach_inbox_id else None
        draft.status, draft.claimed_at, draft.updated_at = "failed", None, now
        draft.error = f"This may or may not have gone. Check the Sent folder of {inbox.email if inbox else 'its inbox'} before trying again."
        run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
        if run is not None and run.status == "sending":
            run.status, run.attention, run.updated_at = "attention", draft.error, now
    return len(stale)


async def _release_fixed(session: AsyncSession, now: datetime) -> None:
    """Prospecting found a good address, or a rep settled this one, so what was held back by it can be read again."""
    held = (await session.execute(select(_d, ProspectRecord).join(ProspectRecord, ProspectRecord.id == _d.contact_id).where(_d.status == "held", _d.hold_reason.in_((BOUNCE_HOLD, ELSEWHERE_HOLD, GRADE_HOLD))))).all()
    for draft, contact in held:
        if rules.can_be_emailed(contact):
            draft.status, draft.hold_reason, draft.updated_at = "draft", None, now


async def _activate_ready(session: AsyncSession, now: datetime) -> None:
    for inbox in (await session.scalars(select(_i).where(_i.status == INBOX_WARMING))).all():
        if now >= limits.ready_from(inbox):
            inbox.status, inbox.updated_at = INBOX_ACTIVE, now


async def plan(session: AsyncSession, now: datetime) -> int:
    """Put each approved email on an inbox with a planned time. The time is what the card shows; the checks that matter come when it's taken."""
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    today, tomorrow = limits.today_of(conf, now), limits.tomorrow_starts(conf, now)
    inboxes = {inbox.id: inbox for inbox in (await session.scalars(select(_i))).all()}
    # What's been placed and can no longer go when it said comes back to be placed again.
    placed = (await session.scalars(select(_d).where(_d.status == "scheduled", _d.claimed_at.is_(None), _d.channel.in_(EMAIL_CHANNELS), or_(_d.send_via.is_(None), _d.send_via != own_mailbox.OWN)))).all()
    moved_on = await own_mailbox.on_live_deals(session, [draft.contact_id for draft in placed])
    for draft in placed:
        inbox = inboxes.get(draft.outreach_inbox_id)
        late = draft.scheduled_for is None or draft.scheduled_for <= now
        if draft.contact_id in moved_on or inbox is None or inbox.status != INBOX_ACTIVE or (late and limits.room(inbox, outreach, now, today) <= 0):
            draft.status, draft.updated_at = "approved", now
    taken = dict((await session.execute(
        select(_d.outreach_inbox_id, func.count()).where(_d.status == "scheduled", _d.scheduled_for < tomorrow, _d.channel.in_(EMAIL_CHANNELS)).group_by(_d.outreach_inbox_id)
    )).tuples().all())  # fmt: skip
    latest = dict((await session.execute(select(_d.outreach_inbox_id, func.max(_d.scheduled_for)).where(_d.status == "scheduled", _d.channel.in_(EMAIL_CHANNELS)).group_by(_d.outreach_inbox_id))).tuples().all())
    left = {inbox.id: limits.room(inbox, outreach, now, today) - taken.get(inbox.id, 0) for inbox in inboxes.values()}
    free = {inbox.id: max(now, inbox.next_send_at or now, (latest[inbox.id] + _AVERAGE_GAP) if latest.get(inbox.id) else now) for inbox in inboxes.values()}
    rows = (await session.execute(
        select(_d, _e, SequenceRecord, RunRecord).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(RunRecord, RunRecord.id == _d.run_id)
        .where(_d.status == "approved", _d.channel.in_(EMAIL_CHANNELS), or_(_d.send_via.is_(None), _d.send_via != PERSONAL), or_(_e.status == "active", _d.channel == REPLY_EMAIL), SequenceRecord.reviewed.is_(True))
        .order_by(func.coalesce(RunRecord.due_at, _d.created_at))
    )).all()  # fmt: skip
    # Follow-ups go first: someone who's already heard from us ahead of someone new (spec 21.4).
    # An answer to a reply goes from the inbox they wrote to, as that's where the thread is.
    found = [(row, _inbox_it_answers(row[0]) or await sticky_inbox(session, row[0].contact_id)) for row in rows]
    live = await own_mailbox.on_live_deals(session, [row[0].contact_id for row in rows])
    mains = await own_mailbox.main_addresses(session, [row[1].sender_id for row in rows])
    placed_count = 0
    for (draft, enrollment, sequence, run), sticky in sorted(found, key=lambda item: item[1] is None):
        if draft.thread == "reply" and draft.channel != REPLY_EMAIL and await last_sent(session, enrollment.id) is None:
            # What it was to follow never went out. A new thread needs a subject, so a rep has to look.
            draft.status, draft.thread, draft.approved_at, draft.approved_by, draft.updated_at = "draft", "new", None, None, now
            draft.error = "There's no earlier email for this to follow, so it needs a subject of its own."
            continue
        if draft.contact_id in live:
            own_mailbox.place(draft, enrollment, sequence, run, mains.get(enrollment.sender_id), conf, now)
            placed_count += draft.status == "scheduled"
            continue
        if sticky is not None:
            inbox = inboxes.get(sticky)
            if inbox is None or limits.cap_today(inbox, outreach, now) <= 0:
                _wait(draft, INBOX_DOWN, now)
                continue
            choices = [inbox]
        else:
            choices = [inbox for inbox in inboxes.values() if inbox.user_id == enrollment.sender_id and limits.cap_today(inbox, outreach, now) > 0]
            if not choices:
                # Someone in warm-up can still go by hand (decision 4 in the plan). The CRM itself never sends in those 21 days.
                warming = any(inbox.user_id == enrollment.sender_id and inbox.status == limits.INBOX_ACTIVE for inbox in inboxes.values())
                _wait(draft, WARMING if warming else NO_INBOX, now, full=warming)
                continue
        best = max(choices, key=lambda item: left[item.id])
        tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
        window = engine.window_of(conf, sequence, enrollment.timezone)
        if left[best.id] <= 0:
            _wait(draft, FULL, now, full=True, until=timing.next_open(tomorrow, tz, window, 0))
            continue
        earliest = max(free[best.id], run.due_at if run is not None and run.due_at else now)
        slot = earliest if timing.in_window(earliest, tz, window) else timing.next_open(earliest, tz, window, 0)
        draft.status, draft.outreach_inbox_id, draft.scheduled_for, draft.capacity_wait, draft.send_note, draft.send_via, draft.updated_at = "scheduled", best.id, slot, False, None, "gmail_api", now
        free[best.id] = slot + _AVERAGE_GAP
        if slot < tomorrow:
            left[best.id] -= 1
        placed_count += 1
    return placed_count


def _hold(draft: OutreachDraftRecord, reason: str, now: datetime) -> None:
    draft.status, draft.hold_reason, draft.scheduled_for, draft.updated_at = "held", reason, None, now


def _back_to_the_rep(draft: OutreachDraftRecord, why: str, now: datetime) -> None:
    draft.status, draft.approved_by, draft.approved_at, draft.scheduled_for, draft.error, draft.updated_at = "draft", None, None, None, why, now


async def _prepare(session: AsyncSession, inbox: OutreachInboxRecord | own_mailbox.OwnSender, draft: OutreachDraftRecord, conf: dict[str, Any], now: datetime) -> SendJob | None:
    """Every check, one last time. None: this one can't go now, so the inbox looks at the next."""
    own = inbox.id is None
    enrollment = await session.get(_e, draft.enrollment_id)
    # An answer to a reply isn't a campaign step. Their campaign can be waiting or over, and the rep has still chosen to send it.
    answering = draft.channel == REPLY_EMAIL
    if enrollment is None or (enrollment.status != "active" and not answering):
        return None
    if not answering and (reason := await rules.stop_now(session, enrollment, conf)) is not None:
        await engine.end(session, enrollment, reason, now=now)
        return None
    contact = await session.get(ProspectRecord, draft.contact_id)
    if contact is None or not rules.can_be_emailed(contact):
        status = contact.email_status if contact is not None else None
        _hold(draft, BOUNCE_HOLD if status == "bounced" else ELSEWHERE_HOLD if status == rules.EMAIL_ELSEWHERE else GRADE_HOLD, now)
        return None
    if not may_reach(contact.email):
        _hold(draft, BLOCKED_NOTE, now)
        return None
    if not own and await own_mailbox.on_live_deals(session, [contact.id]):
        # They've reached a live deal since this was placed, so it's placed again, on their own mailbox.
        draft.status, draft.outreach_inbox_id, draft.scheduled_for, draft.updated_at = "approved", None, None, now
        return None
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
    window = engine.window_of(conf, sequence, enrollment.timezone)
    if not timing.in_window(now, tz, window):
        draft.scheduled_for, draft.updated_at = timing.next_open(now, tz, window, 0), now
        return None
    words = (draft.body or "").strip()
    if not words:
        _hold(draft, "The email is empty.", now)
        return None
    if link_count(words) > MAX_LINKS:
        _hold(draft, "A campaign email can have one link at most.", now)
        return None
    owner = await session.get(UserRecord, inbox.user_id)
    checked = draft_check.check_words(words, draft.channel, contact.first_name, owner.name if owner else None, signed=bool(inbox.signature))
    if stops := (checked.stops if draft.edited else checked.stops_after_fix):
        _back_to_the_rep(draft, stops[0], now)
        return None
    if not draft.edited:
        words = draft.body = draft.generated_body = checked.text
    subject = (draft.subject or "").strip()
    in_reply_to = references = thread_id = None
    if answering:
        answers = (draft.inputs or {}).get("answers") or {}
        if not own and answers.get("inbox_id") != str(inbox.id):
            _hold(draft, "It has to go from the inbox they wrote to.", now)
            return None
        # A Gmail thread belongs to one mailbox. From their own, the headers keep it in the conversation on the other side.
        subject, thread_id, in_reply_to = subject_of_answer(draft), None if own else answers.get("thread_id"), answers.get("rfc")
        earlier = (await session.scalars(select(_d.rfc_message_id).where(_d.contact_id == draft.contact_id, _d.gmail_thread_id == answers.get("thread_id"), _d.rfc_message_id.is_not(None)).order_by(_d.sent_at))).all()
        references = " ".join(item for item in (*earlier, in_reply_to) if item) or None
    elif draft.thread == "reply":
        last = await last_sent(session, enrollment.id)
        if last is None or (not own and last.outreach_inbox_id != inbox.id):
            _hold(draft, "There's no earlier email from this inbox for it to follow.", now)
            return None
        original = (last.subject or "").strip()
        subject = original if original.lower().startswith("re:") else f"Re: {original}"
        thread_id, in_reply_to = last.gmail_thread_id if last.outreach_inbox_id == inbox.id else None, last.rfc_message_id
        earlier = (await session.scalars(select(_d.rfc_message_id).where(_d.enrollment_id == enrollment.id, _d.gmail_thread_id == last.gmail_thread_id, _d.rfc_message_id.is_not(None)).order_by(_d.sent_at))).all()
        references = " ".join(earlier) or None
    elif not subject:
        _hold(draft, "A new thread needs a subject.", now)
        return None
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    gap = random.randint(*SEND_GAP_MINUTES)
    draft.claimed_at, draft.send_attempts, draft.subject, draft.updated_at = now, draft.send_attempts + 1, subject, now
    if run is not None:
        run.status, run.claimed_at, run.attempts, run.updated_at = "sending", now, run.attempts + 1, now
    inbox.sent_today, inbox.next_send_at, inbox.updated_at = inbox.sent_today + 1, now + timedelta(minutes=gap), now
    return SendJob(
        draft_id=draft.id, inbox_id=inbox.id, run_id=draft.run_id, contact_id=draft.contact_id, sender_id=enrollment.sender_id, to=contact.email.strip(), from_email=inbox.email, from_name=owner.name if owner else None, subject=subject,
        body="\n\n".join(part for part in (words, inbox.signature, draft.ps_line) if part), in_reply_to=in_reply_to, references=references, thread_id=thread_id, counted_on=inbox.counted_on,
    )  # fmt: skip


async def claim(session: AsyncSession, now: datetime) -> list[SendJob]:
    """At most one email per inbox: the gap is longer than the minute between runs. A second worker skips whatever's locked."""
    conf = await engine.settings(session)
    outreach = outreach_settings(conf)
    today = limits.today_of(conf, now)
    inboxes = (await session.scalars(select(_i).where(_i.status == INBOX_ACTIVE, or_(_i.next_send_at.is_(None), _i.next_send_at <= now)).with_for_update(skip_locked=True))).all()
    jobs = []
    for inbox in inboxes:
        limits.roll(inbox, today)
        if limits.room(inbox, outreach, now, today) <= 0:
            continue
        due = (await session.scalars(select(_d).where(_d.outreach_inbox_id == inbox.id, _d.status == "scheduled", _d.claimed_at.is_(None), _d.scheduled_for <= now).order_by(_d.scheduled_for).limit(20).with_for_update(skip_locked=True))).all()
        for draft in due:
            if job := await _prepare(session, inbox, draft, conf, now):
                jobs.append(job)
                break
    return jobs


async def _give_back(session: AsyncSession, job: SendJob, inbox: OutreachInboxRecord | None, draft: OutreachDraftRecord, now: datetime) -> None:
    """It didn't go, so it doesn't count."""
    draft.claimed_at, draft.updated_at = None, now
    if inbox is not None and inbox.counted_on == job.counted_on and inbox.sent_today > 0:
        inbox.sent_today -= 1
    run = await session.get(RunRecord, job.run_id) if job.run_id else None
    if run is not None and run.status == "sending":
        run.status, run.updated_at = "waiting", now


async def _failed(session: AsyncSession, job: SendJob, draft: OutreachDraftRecord, error: str, now: datetime) -> None:
    draft.status, draft.error, draft.updated_at = "failed", error, now
    run = await session.get(RunRecord, job.run_id) if job.run_id else None
    if run is not None:
        run.status, run.attention, run.error, run.updated_at = "attention", error, error[:2000], now


async def _not_sent(session: AsyncSession, job: SendJob, inbox: OutreachInboxRecord | None, draft: OutreachDraftRecord, error: GmailError | GoogleError, now: datetime) -> None:
    await _give_back(session, job, inbox, draft, now)
    if inbox is not None:
        inbox.last_error = str(error)
    if job.inbox_id is None and (isinstance(error, GoogleError) or error.reconnect):
        # Their own Gmail can't be used right now, so it waits for that. It doesn't go from anywhere else.
        draft.status, draft.send_via, draft.send_note, draft.scheduled_for = "approved", None, own_mailbox.NO_OWN_GMAIL, None
    elif error.reconnect and inbox is not None:
        limits.mark_disconnected(inbox, str(error), now)
        draft.status = "approved"
    elif error.limited and inbox is not None:
        await inbox_health.pause(session, inbox, str(error), now)
        draft.status = "approved"
    elif error.permanent or draft.send_attempts >= MAX_SEND_ATTEMPTS:
        await _failed(session, job, draft, str(error), now)
    else:
        draft.scheduled_for = now + timedelta(minutes=10 * draft.send_attempts)


async def _record(session: AsyncSession, job: SendJob, draft: OutreachDraftRecord, sent: dict[str, str | None], now: datetime) -> None:
    draft.status, draft.sent_at, draft.claimed_at, draft.updated_at = "sent", now, None, now
    draft.gmail_message_id, draft.gmail_thread_id, draft.rfc_message_id = sent.get("gmail_id"), sent.get("thread_id"), sent.get("message_id")
    activity_id = await touches.log_email(
        session, contact_id=job.contact_id, by=job.sender_id, source="campaign", content=job.body, subject=job.subject, sender=job.from_email, to=job.to, message_id=sent.get("message_id"),
        metadata={"event": "email_sent", "step_index": draft.step_index, "draft_id": str(draft.id), "inbox_id": str(job.inbox_id) if job.inbox_id else None, "gmail_id": sent.get("gmail_id"), "thread_id": sent.get("thread_id")}, now=now,
    )  # fmt: skip
    if job.run_id:
        await sending.record_sent(session, job.run_id, message_id=sent.get("message_id"), gmail_thread_id=sent.get("thread_id"), sender_email=job.from_email, activity_id=activity_id)


async def deliver(sessions: Any, gmail: Gmail, job: SendJob, now: datetime, tokens: Any = None) -> bool:
    """Send one, in its own session. A failure before Gmail takes it can be tried again. One after is recorded as sent regardless."""
    async with sessions() as session:
        inbox = await session.get(_i, job.inbox_id, with_for_update=True) if job.inbox_id else None
        draft = await session.get(_d, job.draft_id)
        if draft is None:
            return False
        try:
            token = await limits.access_token(session, gmail, inbox, now) if job.inbox_id else await tokens(session).access_token(job.sender_id)
            raw = build_raw(from_email=job.from_email, from_name=job.from_name, to=job.to, subject=job.subject, body=job.body, in_reply_to=job.in_reply_to, references=job.references)
            taken = await gmail.send(token, raw, job.thread_id)
        except (GmailError, GoogleError) as error:
            await _not_sent(session, job, inbox, draft, error, now)
            await session.commit()
            return False
        job.delivered = {"gmail_id": taken.get("id"), "thread_id": taken.get("threadId"), "message_id": await gmail.rfc_message_id(token, str(taken.get("id")))}
        try:
            await _record(session, job, draft, job.delivered, now)
            if inbox is not None:
                inbox.last_error = None
            await session.commit()
            return True
        except Exception:
            await session.rollback()
            logger.exception("Campaign email %s went out, but recording it failed", job.draft_id)
    async with sessions() as session:
        sent = job.delivered
        await session.execute(update(_d).where(_d.id == job.draft_id).values(status="sent", sent_at=now, claimed_at=None, gmail_message_id=sent.get("gmail_id"), gmail_thread_id=sent.get("thread_id"), rfc_message_id=sent.get("message_id"), error="It went out, but recording it failed.", updated_at=now))
        if job.run_id:
            await session.execute(update(RunRecord).where(RunRecord.id == job.run_id, RunRecord.status == "sending").values(status="sent", done_at=now, message_id=sent.get("message_id"), error="It went out, but recording it failed.", updated_at=now))
        await session.commit()
    return False


async def run_sends(sessions: Any, gmail: Gmail, now: datetime, tokens: Any = None) -> dict[str, int]:
    """The minute's work: place what's approved, take what's due, send it. ``tokens`` makes the reader of a rep's own Gmail, for those on a live deal."""
    async with sessions() as session:
        expired = await _expire_claims(session, now)
        await _release_fixed(session, now)
        await _activate_ready(session, now)
        placed = await plan(session, now)
        await session.commit()
    async with sessions() as session:
        jobs = await claim(session, now)
        if tokens is not None:
            jobs += await own_mailbox.claim(session, now, _prepare)
        await session.commit()
    sent = 0
    for job in jobs:
        sent += await deliver(sessions, gmail, job, now, tokens)
    return {"expired": expired, "placed": placed, "claimed": len(jobs), "sent": sent}

