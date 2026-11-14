"""The messages in a matched prospect's conversation, from the rep's own screen (Rakesh, 5 Nov): what the rep sent and what they replied, kept as Activity entries.

Only a prospect's conversation reaches this: everyone else was dropped before anything was written. Each message is kept once (a hash key of rep, person,
direction, label and text, so a re-read conversation or a re-sent catch-up adds nothing); the text is kept as the activity's text, clipped.

A reply is handled like any other LinkedIn reply (linkedin_send.events._reply: the activity, the reply agent or the campaign stopping, the rep's alert), with
these guards, so a catch-up never piles up alerts or overrides a person's decision:

* only a reply no older than ``REPLY_FRESH_DAYS`` acts, and only the newest new one of a conversation, so it's one alert per prospect per read;
* none acts for someone marked do not contact, at a Not a fit or DND account, or whose campaign a person already paused or ended;
* every other reply is logged as an Activity only, with no status change and no alert.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import backfill, labels, replies_in
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.read_schemas import MonitorConversation
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord

# How old a reply can be and still stop the sequence and show the rep: the reps' first syncs read long histories, so 30 days for now.
# One line to bring it down to 14 (the catch-up backfill's window, backfill.HOW_FAR).
REPLY_FRESH_DAYS = replies_in.FRESH_DAYS
NOT_A_FIT_STATUSES = ("not_a_fit", "dnd")


async def _may_act(session: AsyncSession, contact: ProspectRecord) -> bool:
    """A reply may stop a sequence and raise the alert unless a person has already decided otherwise."""
    if contact.do_not_contact:
        return False
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    if account is not None and account.account_status in NOT_A_FIT_STATUSES:
        return False
    statuses = set((await session.scalars(select(EnrollmentRecord.status).where(EnrollmentRecord.contact_id == contact.id))).all())
    return not statuses or "active" in statuses or "queued" in statuses


async def take(session: AsyncSession, rep: LinkedInSendRepRecord, contact_id: uuid.UUID, conversation: MonitorConversation, seen: datetime, now: datetime, *, route: str = "address") -> int:
    """``route``: how matcher.find() matched the conversation. What the rep sent is kept for any match; what they replied only for an exact address ("address", "learned"): a match by name never stores
    their words (replies_in.py). Returns how many replies it recorded (a count only: it goes to the intake log, never the text)."""
    contact = await session.get(ProspectRecord, contact_id)
    for message in conversation.messages:
        words = (message.text or "").strip()
        if not words or (message.direction or "").lower() != "sent":
            continue
        key = backfill.key_of(rep.user_id, contact_id, "sent", message.sent_label, words)
        await backfill.touch(session, rep, contact_id, "message", labels.day_of(message.sent_label, seen), key, now, words=words)
    if contact is not None and route in replies_in.STORING_ROUTES:
        return await replies_in.record(session, rep, contact, replies_in.received_of(conversation), seen, now, lambda: _may_act(session, contact))
    return 0
