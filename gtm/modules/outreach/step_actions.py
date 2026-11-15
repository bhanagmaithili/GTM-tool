"""What a rep does with a step that needs them (spec 40.6): Retry, Do it by hand, or Skip. Never twice: a retry checks it hasn't already gone first."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError
from gtm.modules.linkedin_send import queue as linkedin_queue, settings as linkedin_settings
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.linkedin_send.vocabulary import WAITING_NOTE
from gtm.modules.outreach import actions, delivery, inbox_limits, linkedin_touch, touches
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import CONNECT_NOTE_LIMIT, EMAIL_CHANNELS, LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import RunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable

_q = LinkedInSendItemRecord
_t = delivery.tasks


async def _latest_item(session: AsyncSession, draft_id: uuid.UUID) -> LinkedInSendItemRecord | None:
    return await session.scalar(select(_q).where(_q.draft_id == draft_id, _q.status != "cancelled").order_by(_q.approved_at.desc()).limit(1).with_for_update())


async def _gone_already(session: AsyncSession, gmail: Gmail, draft: OutreachDraftRecord, contact: ProspectRecord, now: datetime) -> bool:
    """Looks in the inbox's Sent mail for this email to this person. Not being able to look isn't a yes, so it stops the retry."""
    inbox = await session.get(OutreachInboxRecord, draft.outreach_inbox_id) if draft.outreach_inbox_id else None
    if inbox is None or not contact.email:
        return False
    try:
        token = await inbox_limits.access_token(session, gmail, inbox, now)
        return await gmail.sent_to(token, contact.email.strip(), (draft.subject or "").strip())
    except GmailError as error:
        raise Unprocessable(f"Gmail couldn't be checked, so it hasn't been sent again in case it already went. {error}") from error


async def retry(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, words: str | None, gmail: Gmail, now: datetime) -> None:
    draft, _ = await actions._draft(session, actor, draft_id)
    await linkedin_settings.stop_if_out_of_date(session, actor.user_id)
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if draft.sent_at is not None or draft.status in ("sent", "discarded"):
        raise Unprocessable("This has already gone, or been thrown away.")
    if draft.bounced_at is not None:
        raise Unprocessable("It bounced. Correct the address, or ask an admin to validate it, before trying again.")
    if draft.channel in LINKEDIN_CHANNELS:
        item = await _latest_item(session, draft.id)
        if item is None:
            raise Unprocessable("This isn't with Watchtower. Approve it again.")
        text = (words if words is not None else draft.body or "").strip()
        if not text and draft.channel != "linkedin_connect":
            raise Unprocessable("It needs some words.")
        if draft.channel == "linkedin_connect" and len(text) > CONNECT_NOTE_LIMIT:
            raise Unprocessable(f"LinkedIn cuts a connection note at {CONNECT_NOTE_LIMIT} characters.")
        # Pressing Retry on words they've just changed is their approval of those words.
        if text != (draft.body or "").strip():
            draft.body, draft.edited = text, True
        item.text = text
        delivery.reopen(draft, item, run, now)
        item.detail, draft.send_note = None, WAITING_NOTE
    else:
        contact = await session.get(ProspectRecord, draft.contact_id)
        if contact is not None and await _gone_already(session, gmail, draft, contact, now):
            raise Unprocessable(f"It looks like this already went: {contact.email} has an email with this subject in the Sent folder. Use Do it by hand to log it.")
        draft.status, draft.error, draft.send_attempts, draft.claimed_at = "approved", None, 0, None
        if run is not None and run.status == "attention":
            run.status, run.attention, run.updated_at = "waiting", None, now
    delivery.clear(draft, now)
    await session.commit()


async def done_by_hand(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, note: str | None, now: datetime) -> None:
    """They sent it themselves. It's logged like any touch, and it's never sent again."""
    draft, enrollment = await actions._draft(session, actor, draft_id)
    if draft.sent_at is not None or draft.status == "sent":
        raise Unprocessable("This has already gone.")
    if await linkedin_queue.taken_now(session, draft.id, now):
        raise Unprocessable("Watchtower has this one right now, so it's too late to change.")
    await linkedin_queue.cancel_for_draft(session, draft.id, now)
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    delivery.reopen_run(run, now)
    if draft.channel in EMAIL_CHANNELS:
        contact = await session.get(ProspectRecord, draft.contact_id)
        draft.status, draft.sent_at = "sent", now
        activity_id = await touches.log_email(session, contact_id=draft.contact_id, by=actor.user_id, source="campaign", content=draft.body, subject=draft.subject, sender=actor.email, to=contact.email if contact else None, message_id=None, metadata={"event": "email_sent_by_hand", "draft_id": str(draft.id), "note": note}, now=now)
        if run is not None:
            run.activity_id = activity_id
            await engine.advance(session, run, status="done", outcome="sent", at=now)
    else:
        await linkedin_touch.record_sent(session, draft, actor.user_id, now)
    delivery.mark(draft, delivery.DONE_BY_HAND, None, (note or "").strip() or None, now)
    await session.commit()


async def skip(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """Ends this step, and the campaign moves on as it does today."""
    draft, _ = await actions._draft(session, actor, draft_id)
    delivery.reopen_run(await session.get(RunRecord, draft.run_id) if draft.run_id else None, now)
    await actions.skip(session, actor, draft_id, now)


async def _task(session: AsyncSession, actor: Actor, task_id: uuid.UUID) -> Any:
    row = (await session.execute(select(_t).where(_t.c.id == task_id))).first()
    if row is None:
        raise NotFound("That task doesn't exist.")
    if not actor.is_admin and row.assigned_to_id != actor.user_id:
        raise Unprocessable("This isn't one of your tasks.")
    return row


async def task_retry(session: AsyncSession, actor: Actor, task_id: uuid.UUID, now: datetime) -> None:
    """They didn't send it after all, so it's back on their list. Someone else's closed task isn't reopened for them."""
    await _task(session, actor, task_id)
    await session.execute(update(_t).where(_t.c.id == task_id).values(status="open", completed_at=None, delivery_state=None, reason_code=None, reason_text=None, updated_at=now))
    await session.commit()


async def task_done_by_hand(session: AsyncSession, actor: Actor, task_id: uuid.UUID, note: str | None, now: datetime) -> None:
    """They did send it. It's logged once, and it stays closed."""
    row = await _task(session, actor, task_id)
    await linkedin_touch.log(session, row.entity_id, actor.user_id, (note or "").strip() or None, {"logged_via": "manual", "linkedin_action": "sent", "task_id": str(task_id)}, now)
    await session.execute(update(_t).where(_t.c.id == task_id).values(delivery_state=delivery.DONE_BY_HAND, reason_code=None, reason_text=None, updated_at=now))
    await session.commit()


async def task_skip(session: AsyncSession, actor: Actor, task_id: uuid.UUID, now: datetime) -> None:
    await _task(session, actor, task_id)
    await session.execute(update(_t).where(_t.c.id == task_id).values(delivery_state=delivery.SKIPPED, reason_code=None, reason_text=None, updated_at=now))
    await session.commit()
