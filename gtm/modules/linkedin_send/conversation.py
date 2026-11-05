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
from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import backfill, events, labels
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.read_schemas import MonitorConversation
from gtm.modules.outreach import linkedin_touch
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord

# How old a reply can be and still stop the sequence and show the rep: the reps' first syncs read long histories, so 30 days for now.
# One line to bring it down to 14 (the catch-up backfill's window, backfill.HOW_FAR).
REPLY_FRESH_DAYS = 30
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


async def take(session: AsyncSession, rep: LinkedInSendRepRecord, contact_id: uuid.UUID, conversation: MonitorConversation, seen: datetime, now: datetime) -> None:
    contact = await session.get(ProspectRecord, contact_id)
    fresh: list[tuple[datetime, str, str]] = []  # (at, text, key) of the new replies the sequence should hear about
    for message in conversation.messages:
        words = (message.text or "").strip()
        direction = (message.direction or "").lower()
        if not words or direction not in ("sent", "received"):
            continue
        day = labels.day_of(message.sent_label, seen)
        key = backfill.key_of(rep.user_id, contact_id, direction, message.sent_label, words)
        if direction == "sent":
            await backfill.touch(session, rep, contact_id, "message", day, key, now, words=words)
            continue
        if day is None or day > now.date() or contact is None or not await backfill.first_time(session, rep.user_id, contact_id, key, now):
            continue  # no day to put it on, or read before
        at = datetime.combine(day, time(12))
        if (now - at).days <= REPLY_FRESH_DAYS:
            fresh.append((at, words[: backfill.MAX_TEXT], key))
        else:
            await _log(session, rep, contact_id, words, at, key)
    if not fresh or contact is None:
        return
    fresh.sort()
    acts = await _may_act(session, contact)
    for at, words, key in fresh[:-1] if acts else fresh:
        await _log(session, rep, contact_id, words, at, key)  # older ones of this read: the history, no alert
    if acts:
        at, words, key = fresh[-1]
        await events._reply(session, contact, rep.user_id, key, words, at, now)
        rep.backfilled = (rep.backfilled or 0) + 1


async def _log(session: AsyncSession, rep: LinkedInSendRepRecord, contact_id: uuid.UUID, words: str, at: datetime, key: str) -> None:
    """A reply as history: they wrote it, so it isn't credited to the rep; no status change, no agent, no alert."""
    await linkedin_touch.log(session, contact_id, None, words[: backfill.MAX_TEXT], {"event": "reply_received", "event_type": "reply_received", "channel": "linkedin", "via": "watchtower", "external_id": key, "approximate": True, "backfilled": True, "rep_user_id": str(rep.user_id)}, at)
    rep.backfilled = (rep.backfilled or 0) + 1
