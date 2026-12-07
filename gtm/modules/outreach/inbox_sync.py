"""What comes back to an outreach inbox, read every 3 minutes (spec 22.4 and 22.5): replies, out-of-offices, bounces, and what a rep sent by hand.

Only mail about someone in the CRM counts. These inboxes also carry warm-up traffic, which is neither a reply nor a manual send, so it
touches nothing.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from email.utils import getaddresses, parseaddr
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, HistoryTooOld, MailMessage
from gtm.modules.email_replies import hook as reply_hook
from gtm.modules.outreach import inbox_health, inbox_limits as limits, replies_elsewhere
from gtm.modules.outreach import one_off, replies, touches
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import BOUNCE_HOLD, EMAIL_CHANNELS, INBOX_DISCONNECTED
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, inbound, sending
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.domains import TEST_PROSPECT_PATTERN, could_play_a_prospect, mailbox_of, reply_sender

logger = logging.getLogger(__name__)
_d = OutreachDraftRecord
_i = OutreachInboxRecord
_AUTO_HEADERS = ("x-autoreply", "x-autorespond", "x-auto-response-suppress")


def _address(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()


def _is_auto(message: MailMessage) -> bool:
    automatic = message.header("auto-submitted").strip().lower()
    reason = "auto_reply" if (automatic and automatic != "no") or any(message.header(name) for name in _AUTO_HEADERS) else None
    return inbound.is_auto_reply(message.header("subject"), reason)


async def _contact_by_email(session: AsyncSession, address: str) -> ProspectRecord | None:
    if not address:
        return None
    return await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == address).limit(1))


async def _test_prospect_written_to(session: AsyncSession, inbox: OutreachInboxRecord, sender: str) -> ProspectRecord | None:
    """Whoever this inbox last wrote to at one of this person's test addresses. Their answer has no tag on it."""
    if not could_play_a_prospect(sender):
        return None
    rows = (await session.scalars(
        select(ProspectRecord).join(_d, _d.contact_id == ProspectRecord.id).where(_d.outreach_inbox_id == inbox.id, _d.sent_at.is_not(None), ProspectRecord.email.op("~*")(TEST_PROSPECT_PATTERN)).order_by(_d.sent_at.desc())
    )).all()  # fmt: skip
    return next((row for row in rows if mailbox_of(row.email) == sender), None)


async def _draft_in_thread(session: AsyncSession, inbox: OutreachInboxRecord, thread_id: str | None) -> OutreachDraftRecord | None:
    if not thread_id:
        return None
    return await session.scalar(select(_d).where(_d.outreach_inbox_id == inbox.id, _d.gmail_thread_id == thread_id, _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(1))


async def _fix_contact(session: AsyncSession, contact: ProspectRecord, now: datetime) -> None:
    """Prospecting looks for a good address. A step that's already waiting stays held until it does."""
    if contact.company_id is None or not queueing.automatic_allowed():
        return
    slot = await queueing.usable_slot(session, "fix_contact")
    if slot is None:
        return
    section = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.company_id == contact.company_id).limit(1))
    await queueing.queue_run(session, slot, contact.company_id, "fix_contact", now, section=section, contact_id=contact.id)


async def _bounced_draft(session: AsyncSession, inbox: OutreachInboxRecord, message: MailMessage, addresses: list[str]) -> OutreachDraftRecord | None:
    if found := await _draft_in_thread(session, inbox, message.thread_id):
        return found
    references = message.header("references").split()
    if ids := inbound.original_ids(message.header("in-reply-to") or None, references, message.text):
        if found := await session.scalar(select(_d).where(_d.outreach_inbox_id == inbox.id, _d.rfc_message_id.in_(ids)).limit(1)):
            return found
    for address in addresses:
        contact = await _contact_by_email(session, address)
        if contact is not None and (found := await session.scalar(select(_d).where(_d.outreach_inbox_id == inbox.id, _d.contact_id == contact.id, _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(1))):
            return found
    return None


async def _on_bounce(session: AsyncSession, inbox: OutreachInboxRecord, message: MailMessage, outreach: dict[str, Any], now: datetime) -> None:
    failed = message.header("x-failed-recipients")
    addresses = [address for _, address in getaddresses([failed])] if failed else inbound.bounced_addresses(message.text)
    addresses = [address.lower() for address in addresses if address]
    draft = await _bounced_draft(session, inbox, message, addresses)
    contact = await session.get(ProspectRecord, draft.contact_id) if draft is not None else None
    if contact is None:
        # A warm-up address, or someone who isn't in the CRM: nothing to mark, and it isn't a campaign bounce.
        return
    await reply_hook.keep(session, inbox, message, draft=draft, sender=contact.email or "", now=now, is_bounce=True)  # the person whose address failed, not the mail system that said so
    if draft.bounced_at is not None:
        return
    draft.status, draft.bounced_at, draft.error, draft.updated_at = "failed", now, f"Bounced: {contact.email} couldn't be reached.", now
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.status, run.bounced_at, run.updated_at = "bounced", now, now
    contact.email_status, contact.updated_at = "bounced", now
    waiting = (await session.scalars(select(_d).where(_d.contact_id == contact.id, _d.channel.in_(EMAIL_CHANNELS), _d.status.in_(("draft", "approved", "scheduled")), _d.claimed_at.is_(None)))).all()
    for other in waiting:
        other.status, other.hold_reason, other.scheduled_for, other.capacity_wait, other.send_note, other.updated_at = "held", BOUNCE_HOLD, None, False, None, now
    await _fix_contact(session, contact, now)
    await inbox_health.refresh(session, inbox, outreach, now)


async def _on_sent(session: AsyncSession, inbox: OutreachInboxRecord, message: MailMessage, conf: dict[str, Any], now: datetime) -> None:
    """Something left this inbox. Ours is already recorded. Anything else to a contact was sent by hand, and counts against the cap."""
    if await session.scalar(select(_d.id).where(_d.outreach_inbox_id == inbox.id, _d.gmail_message_id == message.id).limit(1)):
        return
    # A one-off the rep sent from the CRM is already counted and on the timeline (one_off.send).
    if await one_off.sent_here(session, message.id):
        return
    to = [address.lower() for _, address in getaddresses([message.header("to")]) if address]
    contact = None
    for address in to:
        contact = contact or await _contact_by_email(session, address)
    if contact is None:
        return
    # A worker's just handed it to Gmail and hasn't said so yet.
    if await session.scalar(select(_d.id).where(_d.outreach_inbox_id == inbox.id, _d.contact_id == contact.id, _d.claimed_at.is_not(None)).limit(1)):
        return
    rfc = message.header("message-id") or None
    if await touches.already_logged(session, rfc):
        return
    limits.roll(inbox, await limits.days_for(session, conf, now, [inbox.user_id]))
    inbox.sent_today_manual += 1
    draft = await session.scalar(select(_d).where(_d.contact_id == contact.id, _d.channel.in_(EMAIL_CHANNELS), _d.status == "approved", _d.manual_opened_at.is_not(None), _d.outreach_inbox_id == inbox.id).order_by(_d.manual_opened_at.desc()).limit(1))
    activity_id = await touches.log_email(
        session, contact_id=contact.id, by=inbox.user_id, source="campaign" if draft is not None else "manual", content=message.text, subject=message.header("subject"), sender=inbox.email, to=contact.email, message_id=rfc,
        metadata={"event": "email_sent_manually", "inbox_id": str(inbox.id), "gmail_id": message.id, "thread_id": message.thread_id, **({"draft_id": str(draft.id), "step_index": draft.step_index} if draft is not None else {})}, now=now,
    )  # fmt: skip
    if draft is None:
        return
    draft.status, draft.sent_at, draft.gmail_message_id, draft.gmail_thread_id, draft.rfc_message_id, draft.subject, draft.capacity_wait, draft.send_note, draft.updated_at = "sent", now, message.id, message.thread_id, rfc, message.header("subject") or draft.subject, False, None, now
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.status = "sending"
        await session.flush()
        await sending.record_sent(session, run.id, message_id=rfc, gmail_thread_id=message.thread_id, sender_email=inbox.email, activity_id=activity_id)


async def _on_inbound(session: AsyncSession, inbox: OutreachInboxRecord, message: MailMessage, sender: str, now: datetime) -> None:
    draft = await _draft_in_thread(session, inbox, message.thread_id)
    contact = await session.get(ProspectRecord, draft.contact_id) if draft is not None else None
    if contact is None:
        contact = await _contact_by_email(session, sender) or await _test_prospect_written_to(session, inbox, sender)
        # Someone we wrote to: in a campaign, or with a one-off from this inbox (one_off).
        if contact is None or not (await session.scalar(select(_d.id).where(_d.contact_id == contact.id, _d.sent_at.is_not(None)).limit(1)) or await one_off.heard_one(session, inbox, contact.id)):
            return
    sender = reply_sender(sender, contact.email)
    rfc = message.header("message-id") or None
    await reply_hook.keep(session, inbox, message, draft=draft, sender=sender, now=now)
    if await touches.already_logged(session, rfc):
        # A rep's own mailbox can read it first and end the campaign. The agent still has to, as it's what honours an opt-out.
        if not _is_auto(message) and (logged := await replies_elsewhere.unread(session, contact.id, rfc)) is not None:
            await replies.received(session, contact, draft, activity_id=logged, inbox=inbox, message=message, sender=sender, now=now)
        return
    if _is_auto(message):
        await inbound.on_auto_reply(session, contact.id, back=inbound.return_date(f"{message.header('subject')}\n{message.text}", now.date()))
        return
    activity_id = await touches.log_email(
        session, contact_id=contact.id, by=None, source="campaign", content=message.text, subject=message.header("subject"), sender=sender, to=inbox.email, message_id=rfc,
        metadata={"event": "reply_received", "event_type": "reply_received", "inbox_id": str(inbox.id), "gmail_id": message.id, "thread_id": message.thread_id, **({"draft_id": str(draft.id)} if draft is not None else {})}, now=now,
    )  # fmt: skip
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id) if draft is not None else None
    await replies_elsewhere.tell_the_rep(session, contact.id, enrollment.sender_id if enrollment is not None else None, message_id=rfc, subject=message.header("subject"), text=message.text, now=now)
    # With no agent to read it, a reply ends their campaign as it does everywhere else.
    if not await replies.received(session, contact, draft, activity_id=activity_id, inbox=inbox, message=message, sender=sender, now=now):
        await inbound.on_reply(session, contact.id, at=now)


async def handle(session: AsyncSession, inbox: OutreachInboxRecord, message: MailMessage, conf: dict[str, Any], now: datetime) -> None:
    labels = set(message.labels)
    if labels & {"DRAFT", "SPAM", "TRASH"}:
        return
    if "SENT" in labels:
        await _on_sent(session, inbox, message, conf, now)
        return
    sender = _address(message.header("from"))
    if inbound.is_bounce(sender, message.header("subject")):
        await _on_bounce(session, inbox, message, outreach_settings(conf), now)
        return
    await _on_inbound(session, inbox, message, sender, now)


async def sync_one(session: AsyncSession, gmail: Gmail, inbox: OutreachInboxRecord, conf: dict[str, Any], now: datetime) -> int:
    from gtm.modules.outreach import alias_sync  # it hands messages to handle() here, so it can't be imported at the top

    token = await limits.access_token(session, gmail, inbox, now)
    if not inbox.history_id:
        inbox.history_id, inbox.last_synced_at = str((await gmail.profile(token)).get("historyId") or "") or None, now
        return 0
    try:
        ids, latest = await gmail.added_since(token, inbox.history_id)
    except HistoryTooOld:
        ids, latest = await gmail.recent_ids(token), str((await gmail.profile(token)).get("historyId") or "") or None
    for gmail_id in ids:
        message = await gmail.message(token, gmail_id)
        if message is not None:
            # Mail about one of its aliases is the alias's (alias_sync), as it is when a mailbox from Connections carries them.
            alias = await alias_sync.of_inbox(session, inbox, message)
            await handle(session, alias or inbox, message, conf, now)
            if alias is not None:
                alias.last_synced_at = now
    inbox.history_id, inbox.last_synced_at, inbox.last_error, inbox.updated_at = latest or inbox.history_id, now, None, now
    return len(ids)


async def run_sync(sessions: Any, gmail: Gmail, now: datetime) -> dict[str, int]:
    """Each inbox on its own, so one with a problem doesn't hold up the rest."""
    async with sessions() as session:
        # An alias is read through the sync of the mailbox it sends through (alias_sync), so it has no reading of its own here.
        ids: list[uuid.UUID] = list((await session.scalars(select(_i.id).where(_i.status != INBOX_DISCONNECTED, _i.kind != "alias"))).all())
    read = failed = 0
    for inbox_id in ids:
        async with sessions() as session:
            inbox = await session.get(_i, inbox_id, with_for_update=True, populate_existing=True)
            if inbox is None:
                continue
            conf = await engine.settings(session)
            try:
                read += await sync_one(session, gmail, inbox, conf, now)
                await inbox_health.refresh(session, inbox, outreach_settings(conf), now)
                await session.commit()
            except GmailError as error:
                await session.rollback()
                failed += 1
                inbox = await session.get(_i, inbox_id, with_for_update=True, populate_existing=True)
                if inbox is not None:
                    if error.reconnect:
                        limits.lost_grant(inbox, str(error), now)
                    else:
                        inbox.last_error = str(error)
                    await session.commit()
            except Exception:
                await session.rollback()
                failed += 1
                logger.exception("Reading outreach inbox %s failed", inbox_id)
    # Aliases are read by their main mailbox's sync. Their week's counts, and the bounce pause, are kept here all the same.
    async with sessions() as session:
        outreach = outreach_settings(await engine.settings(session))
        for alias in (await session.scalars(select(_i).where(_i.kind == "alias", _i.status != INBOX_DISCONNECTED).with_for_update(skip_locked=True))).all():
            await inbox_health.refresh(session, alias, outreach, now)
        await session.commit()
    return {"inboxes": len(ids), "messages": read, "failed": failed}
