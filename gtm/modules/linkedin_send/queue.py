"""What Watchtower may send next, and what became of it (spec 36.1, 36.4 and 36.5). Nothing goes on here unless a rep approved that exact text."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone
from gtm.modules.linkedin_send import health, settings as send_settings, typed, versions
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord, LinkedInSendRepRecord
from gtm.modules.linkedin_send.vocabulary import (
    ALREADY_CONNECTED,
    CONFIRMED_EARLIER,
    CONFIRMED_VIA,
    MARKED_NOTE,
    NOT_FOUND_NOTE,
    NOT_FOUND_VIA,
    APPROVED,
    BLOCKED,
    BLOCKED_NOTE,
    CANCELLED,
    CONNECT,
    CONNECT_FIXED_IN,
    FAILED,
    FAILURES_BEFORE_PAUSE,
    LIMIT_REACHED,
    MAX_TRIES,
    MESSAGE,
    NO_PROFILE_NOTE,
    NOT_CONNECTED,
    NOT_SENT_NOTE,
    OPEN,
    PICK_GOES_STALE,
    PICKED,
    PROFILE_NOT_FOUND,
    SENT,
    SKIPPED_BY_REP,
    UNSENT_AFTER_WORKING_DAYS,
    WAITING_NOTE,
)
from gtm.modules.outreach import delivery, fit_hold, linkedin_touch
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord, SendAttemptRecord
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS, REPLY_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, stops, timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.outbound import may_reach

_q = LinkedInSendItemRecord
_d = OutreachDraftRecord
_GONE = ("sent", "skipped", "discarded", "failed", "draft")


def _kind(channel: str) -> str:
    return CONNECT if channel == "linkedin_connect" else MESSAGE


async def on_approved(session: AsyncSession, draft: OutreachDraftRecord, approved_by: uuid.UUID | None, now: datetime, *, marked_by_rep: bool = False) -> None:
    """Approving a LinkedIn step puts its words on the rep's queue, if Watchtower sends for them. If not, it stays as it was: theirs to send by hand."""
    if draft.channel not in LINKEDIN_CHANNELS:
        return
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id)
    rep_id = enrollment.sender_id if enrollment is not None else None
    if not await send_settings.sends_for(session, rep_id):
        return  # not on, or a Watchtower that only reads (0.3.9 and later never sends): nothing to queue, the step stays the rep's to send by hand
    contact = await session.get(ProspectRecord, draft.contact_id)
    if contact is None or not (contact.linkedin_url or "").strip():
        draft.send_note = NO_PROFILE_NOTE
        return
    if not may_reach(contact.email):
        draft.send_note = BLOCKED_NOTE
        return
    await cancel_for_draft(session, draft.id, now)
    session.add(_q(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=draft.contact_id, draft_id=draft.id, campaign_step_id=draft.run_id, kind=_kind(draft.channel), text=(draft.body or "").strip(), status=APPROVED, approved_at=now, approved_by=approved_by, attempts=0, marked_by_rep=marked_by_rep, created_at=now, updated_at=now))
    draft.send_note = MARKED_NOTE if marked_by_rep else WAITING_NOTE
    await session.flush()


async def cancel_for_draft(session: AsyncSession, draft_id: uuid.UUID, now: datetime) -> None:
    await session.execute(update(_q).where(_q.draft_id == draft_id, _q.status.in_(OPEN)).values(status=CANCELLED, updated_at=now))


async def taken_now(session: AsyncSession, draft_id: uuid.UUID, now: datetime) -> bool:
    """Watchtower has it in hand, so it may be going this minute."""
    picked = await session.scalar(select(_q.picked_at).where(_q.draft_id == draft_id, _q.status == PICKED))
    return picked is not None and now - picked < PICK_GOES_STALE


async def _count(session: AsyncSession, rep_id: uuid.UUID, kind: str, since: datetime) -> int:
    return await session.scalar(select(func.count()).select_from(_q).where(_q.rep_user_id == rep_id, _q.kind == kind, _q.status == SENT, _q.sent_at >= since)) or 0


async def _in_hand(session: AsyncSession, rep_id: uuid.UUID, kind: str) -> int:
    return await session.scalar(select(func.count()).select_from(_q).where(_q.rep_user_id == rep_id, _q.kind == kind, _q.status == PICKED)) or 0


async def counts(session: AsyncSession, rep: LinkedInSendRepRecord | None, rep_id: uuid.UUID, now: datetime) -> dict[str, int]:
    day = timing.day_start(now, send_settings.zone_of(rep))
    week = send_settings.week_start(rep, now)
    pending = await session.scalar(select(func.count()).select_from(ContactLinkedInLinkRecord).where(ContactLinkedInLinkRecord.user_id == rep_id, ContactLinkedInLinkRecord.status == "pending")) or 0
    return {"connects_today": await _count(session, rep_id, CONNECT, day), "connects_week": await _count(session, rep_id, CONNECT, week), "messages_today": await _count(session, rep_id, MESSAGE, day), "pending_invites": pending}


async def _room(session: AsyncSession, limits: dict[str, Any], rep: LinkedInSendRepRecord, rep_id: uuid.UUID, now: datetime) -> dict[str, int]:
    """What's left of today's and this week's caps, less what Watchtower already holds."""
    seen = await counts(session, rep, rep_id, now)
    connect = min(limits["daily_connect_cap"] - seen["connects_today"], limits["weekly_connect_cap"] - seen["connects_week"]) - await _in_hand(session, rep_id, CONNECT)
    if seen["pending_invites"] >= limits["pending_invite_cap"]:
        connect = 0
    return {CONNECT: max(connect, 0), MESSAGE: max(limits["daily_message_cap"] - seen["messages_today"] - await _in_hand(session, rep_id, MESSAGE), 0)}


def may_send_now(limits: dict[str, Any], rep: LinkedInSendRepRecord, now: datetime) -> bool:
    if not send_settings.is_on(limits, rep):
        return False
    if rep.paused_until is not None and rep.paused_until > now:
        return False
    return send_settings.in_hours(limits, rep, now)


async def next_items(session: AsyncSession, rep_id: uuid.UUID, limit: int, now: datetime, *, client: str | None = None, send_now_only: bool = False) -> list[dict[str, Any]]:
    """Their approved items, Send now first, then oldest first, never past the caps. With the switch off, a pause on, or a Watchtower older than the minimum, nothing.
    Outside working hours, only what a rep pressed Send now on (spec 43.2)."""
    limits = await send_settings.load(session)
    rep = await send_settings.rep_of(session, rep_id)
    rep.last_poll_at, rep.updated_at = now, now
    send_settings.note_client(rep, client)
    paused = rep.paused_until is not None and rep.paused_until > now
    if not versions.may_send(rep.last_client, limits["min_version"]) or not send_settings.is_on(limits, rep) or paused:
        await session.commit()
        return []
    only_pressed = send_now_only or not send_settings.in_hours(limits, rep, now)
    room = await _room(session, limits, rep, rep_id, now)
    rows = (await session.execute(
        select(_q, _d, ProspectRecord, EnrollmentRecord).outerjoin(_d, _d.id == _q.draft_id).join(ProspectRecord, ProspectRecord.id == _q.contact_id).outerjoin(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id)
        .where(_q.rep_user_id == rep_id, _q.status == APPROVED, (_q.not_before.is_(None)) | (_q.not_before <= now), _q.draft_id.is_not(None) | _q.contact_id.not_in(gone.people()), *((_q.send_now.is_(True),) if only_pressed else ()))
        .order_by(_q.send_now.desc(), _q.approved_at, _q.id).with_for_update(of=_q, skip_locked=True)
    )).all()  # fmt: skip
    held = await fit_hold.notes_for(session, {draft.enrollment_id for _, draft, _, _ in rows if draft is not None and draft.channel not in REPLY_CHANNELS})
    past_optout = await stops.past_optout(session, {draft.enrollment_id for _, draft, _, _ in rows if draft is not None and draft.enrollment_id})
    items = []
    for item, draft, contact, enrollment in rows:
        if draft is not None and draft.status in _GONE:
            item.status, item.updated_at = CANCELLED, now
            continue
        if draft is not None and draft.status == APPROVED and draft.enrollment_id in held:
            item.status, item.updated_at = CANCELLED, now
            fit_hold.hold(draft, held[draft.enrollment_id], now)
            continue
        # Held by a pause or a reply, or they've asked not to be contacted: it waits, and it isn't sent.
        if (contact.do_not_contact and not (draft is not None and draft.enrollment_id in past_optout)) or (draft is not None and (draft.status != APPROVED or (enrollment.status != "active" and draft.channel not in REPLY_CHANNELS))):
            continue
        if len(items) >= limit or room[item.kind] <= 0:
            continue
        room[item.kind] -= 1
        item.status, item.picked_at, item.updated_at = PICKED, now, now
        items.append({"item_id": item.id, "kind": item.kind, "contact_id": item.contact_id, "name": contact.name, "linkedin_url": item.resolved_profile_url or contact.linkedin_url, "text": item.text, "campaign_step_id": item.campaign_step_id, "send_now": item.send_now})
    await session.commit()
    return items


async def back_to_rep(session: AsyncSession, draft: OutreachDraftRecord, note: str, now: datetime) -> None:
    """On Review & send again, to approve or skip. The words stay as they were."""
    if draft.status == APPROVED:
        draft.status, draft.approved_by, draft.approved_at = "draft", None, None
    draft.send_note, draft.updated_at = note, now


async def _pause_after_failures(session: AsyncSession, rep: LinkedInSendRepRecord, now: datetime) -> None:
    await health.report(session, rep.user_id, "failures", f"{rep.failures_in_row} sends in a row failed.", now, now)


def record_attempt(session: AsyncSession, item: LinkedInSendItemRecord, result: str, detail: str | None, client: str | None, started: datetime | None, finished: datetime) -> None:
    """Which Watchtower said what, as every try is kept (spec 40.10)."""
    session.add(SendAttemptRecord(
        id=uuid.uuid4(), step_id=item.draft_id, queue_item_id=item.id, channel=f"linkedin_{item.kind}", attempt_no=item.attempts, started_at=started or finished, finished_at=finished, result=result,
        reason_text=(detail or None) and detail[:2000], client=(client or None) and client[:100], override=bool(item.send_now), pressed_by=item.send_now_by,
    ))  # fmt: skip


async def acknowledge(session: AsyncSession, rep_id: uuid.UUID, item_id: uuid.UUID, status: str, detail: str | None, sent_at: datetime | None, resolved_url: str | None, now: datetime, *, client: str | None = None) -> None:
    item = await session.get(_q, item_id, with_for_update=True, populate_existing=True)
    if item is None or item.rep_user_id != rep_id:
        raise NotFound("That isn't on your queue.")
    if item.status not in OPEN:
        await session.commit()
        return
    if status == SENT and item.status != PICKED:
        raise Unprocessable("That one wasn't handed to Watchtower, so it can't have been sent.")
    draft = await session.get(_d, item.draft_id) if item.draft_id else None
    rep = await send_settings.rep_of(session, rep_id)
    run = await session.get(RunRecord, draft.run_id) if draft is not None and draft.run_id else None
    item.attempts, item.detail, item.updated_at = item.attempts + 1, (detail or None) and detail[:2000], now
    item.resolved_profile_url = resolved_url or item.resolved_profile_url
    client = client or rep.last_client
    record_attempt(session, item, status, detail, client, item.picked_at, now)
    # An old Watchtower's mistake says nothing about LinkedIn or this person: it's tried again, and it isn't held against the rep.
    old_client = versions.older_than(client, CONNECT_FIXED_IN)
    if status == NOT_CONNECTED and old_client:
        status = FAILED
    item.status = status
    if not (status == FAILED and old_client):
        rep.failures_in_row = rep.failures_in_row + 1 if status == FAILED else 0
    if item.marked_by_rep and draft is not None and status in (SENT, ALREADY_CONNECTED):
        await _marked_by_rep(session, item, draft, rep_id, status, detail, sent_at or now, now)
    elif status == SENT:
        item.sent_at = sent_at or now
        if draft is not None:
            await linkedin_touch.record_sent(session, draft, rep_id, item.sent_at, via="watchtower")
            delivery.mark(draft, None, None, delivery.ALREADY_PENDING if "pending" in (detail or "").lower() else None, now)
        else:
            await typed.record_sent(session, item, rep_id, item.sent_at)
    elif status == ALREADY_CONNECTED:
        await linkedin_touch.set_link(session, item.contact_id, rep_id, "connected", now)
        contact = await session.get(ProspectRecord, item.contact_id)
        if contact is not None and (contact.linkedin_status or "none") in ("none", "sent"):
            contact.linkedin_status = "accepted"
        await _end_step(session, draft, run, status, now)
        if draft is not None:
            delivery.mark(draft, None, None, delivery.ALREADY_CONNECTED, now)
        await _tell_if_typed(session, item, draft, status, now)
    elif status in (NOT_CONNECTED, PROFILE_NOT_FOUND, SKIPPED_BY_REP, BLOCKED):
        await _needs_you(session, item, draft, status, detail, now)
    elif status == LIMIT_REACHED:
        await _waits_for_tomorrow(session, item, draft, rep, status, now)
    elif status == FAILED:
        limits = await send_settings.load(session)
        if item.attempts < MAX_TRIES:
            item.status, item.picked_at, item.not_before = APPROVED, None, send_settings.next_try(rep, limits, now)
            if draft is not None:
                delivery.mark(draft, delivery.RETRYING, "failed", delivery.LINKEDIN_FAILED, now, next_at=item.not_before)
        else:
            await _needs_you(session, item, draft, status, detail, now)
        if rep.failures_in_row >= FAILURES_BEFORE_PAUSE:
            await _pause_after_failures(session, rep, now)
    await session.commit()


async def _marked_by_rep(session: AsyncSession, item: LinkedInSendItemRecord, draft: OutreachDraftRecord, rep_id: uuid.UUID, status: str, detail: str | None, at: datetime, now: datetime) -> None:
    """The rep said they'd already sent it. Watchtower found their invitation, or a connection: the step is done, logged as theirs.
    It found neither and sent it now: logged as sent, said so on the card and the activity, and counted for admins."""
    item.sent_at = at
    already = status == ALREADY_CONNECTED or "pending" in (detail or "").lower()
    if already:
        await linkedin_touch.record_sent(session, draft, rep_id, at, via="watchtower", content=CONFIRMED_EARLIER, extra={"marked": CONFIRMED_VIA})
        delivery.mark(draft, None, None, delivery.ALREADY_CONNECTED if status == ALREADY_CONNECTED else delivery.ALREADY_PENDING, now)
        if status == ALREADY_CONNECTED:
            await linkedin_touch.set_link(session, item.contact_id, rep_id, "connected", now)
            contact = await session.get(ProspectRecord, item.contact_id)
            if contact is not None and (contact.linkedin_status or "none") in ("none", "sent"):
                contact.linkedin_status = "accepted"
        return
    await linkedin_touch.record_sent(session, draft, rep_id, at, via="watchtower", extra={"marked": NOT_FOUND_VIA}, content=f"{(draft.body or '').strip()}\n\n{NOT_FOUND_NOTE}".strip())
    delivery.mark(draft, None, None, None, now)
    draft.send_note = NOT_FOUND_NOTE


async def _needs_you(session: AsyncSession, item: LinkedInSendItemRecord, draft: OutreachDraftRecord | None, status: str, detail: str | None, now: datetime) -> None:
    """It can't go without the rep. The step waits for them: Retry, Do it by hand or Skip (spec 40.6)."""
    if draft is None:
        await _tell_if_typed(session, item, draft, status, now)
        return
    code, words = delivery.linkedin_reason(status, detail, item.kind)
    delivery.mark(draft, delivery.NEEDS_YOU, code, words, now)
    draft.send_note = None


async def _waits_for_tomorrow(session: AsyncSession, item: LinkedInSendItemRecord, draft: OutreachDraftRecord | None, rep: LinkedInSendRepRecord, status: str, now: datetime) -> None:
    """Hitting a limit isn't a try, and nothing's wrong with the step."""
    if draft is None:
        await _tell_if_typed(session, item, draft, status, now)
        return
    item.status, item.picked_at, item.attempts = APPROVED, None, max(item.attempts - 1, 0)
    item.not_before = send_settings.next_working_morning(rep, await send_settings.load(session), now)
    delivery.mark(draft, delivery.QUEUED, "limit_reached", delivery.LIMIT_USED, now, next_at=item.not_before)


async def _tell_if_typed(session: AsyncSession, item: LinkedInSendItemRecord, draft: OutreachDraftRecord | None, status: str, now: datetime) -> None:
    if draft is None and status != SKIPPED_BY_REP:
        await typed.did_not_go(session, item, status, now)


async def _end_step(session: AsyncSession, draft: OutreachDraftRecord | None, run: RunRecord | None, outcome: str, now: datetime) -> None:
    """This step won't go, and the campaign moves on without it."""
    if draft is not None:
        draft.status, draft.send_note, draft.updated_at = "skipped", None, now
    if run is not None:
        await engine.advance(session, run, status="skipped", outcome=outcome, at=now)


async def sweep(session: AsyncSession, now: datetime) -> int:
    """Taken and never answered goes back on the queue, and anything unsent after 3 working days goes back to the rep to approve again."""
    await session.execute(update(_q).where(_q.status == PICKED, _q.picked_at < now - PICK_GOES_STALE).values(status=APPROVED, picked_at=None, updated_at=now))
    rows = (await session.execute(select(_q, LinkedInSendRepRecord).outerjoin(LinkedInSendRepRecord, LinkedInSendRepRecord.user_id == _q.rep_user_id).where(_q.status == APPROVED))).all()
    returned = 0
    for item, rep in rows:
        if send_settings.working_days_since(rep, item.approved_at, now) < UNSENT_AFTER_WORKING_DAYS:
            continue
        item.status, item.detail, item.updated_at = CANCELLED, "Not sent in 3 working days.", now
        draft = await session.get(_d, item.draft_id) if item.draft_id else None
        if draft is not None:
            await back_to_rep(session, draft, NOT_SENT_NOTE, now)
        else:
            await typed.did_not_go(session, item, CANCELLED, now)
        returned += 1
    await session.flush()
    return returned
