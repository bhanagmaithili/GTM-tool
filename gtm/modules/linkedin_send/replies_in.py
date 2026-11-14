"""What a prospect wrote back on LinkedIn, recorded from the rep's Messaging read (R20, Rakesh 14 Nov 2026).

A received message becomes ONE `reply_received` activity (channel linkedin, via watchtower-monitor, credited to nobody, as an email reply is) when the conversation is matched to
the prospect by an EXACT ADDRESS: the public /in/ address, or an address learned for this rep (a member id the rep paired by visiting the profile, or an answered "Is this them?" Yes).
A match by name alone never stores text (the wrong stranger's words must not land on a prospect's timeline or end a campaign); its text is held for the rep's answer (held_text.py).

* Date: the message's own day label (labels.day_of), never the read time when the label gives a day; without one nothing is recorded.
* Once: a key of rep, prospect, day and a hash of the text (so "Today" read tonight and "Yesterday" read tomorrow are one reply), and an activity check, so the same reply posted by the
  events route (linkedin_sender "reply" event) or recorded before this key existed is not counted twice.
* Consequences (the link "replied", follow_up, the reply agent or the campaign stopping) run once per read, for the newest new reply, as events._reply does for the events route.
* The text is never written to the intake log or to any logger.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import backfill, labels
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.read_schemas import MonitorConversation
from gtm.modules.outreach import linkedin_touch
from gtm.modules.prospects.models import ProspectRecord

VIA = "watchtower-monitor"
MAX_TEXT = 4000
FRESH_DAYS = 30  # a reply no older than this may act (stop the sequence, alert); older ones are history only (conversation.REPLY_FRESH_DAYS is the same number)
STORING_ROUTES = ("address", "learned")  # how matcher.find() matched: never "name" or "by_name_queue"
_a = linkedin_touch._activities


def clip(words: str | None) -> str:
    """The text as it is kept: trimmed and cut at 4000, line breaks as written."""
    return (words or "").strip()[:MAX_TEXT]


def _same_words(words: str | None) -> str:
    return " ".join((words or "").split())[:MAX_TEXT]


def key_of(rep_id: uuid.UUID, contact_id: uuid.UUID, day: date, words: str) -> str:
    """One reply per rep, person, day and text. The text goes in as a hash only."""
    return hashlib.sha256("|".join((str(rep_id), str(contact_id), "reply", day.isoformat(), _same_words(words))).encode()).hexdigest()


def received_of(conversation: MonitorConversation) -> list[tuple[str | None, str]]:
    """(day label, text) of every received message: the thread's messages and new_received (0.4.15) together, each once. A message sent by the rep, or with no direction (a group chat), is never here."""
    found: list[tuple[str | None, str]] = []
    for label, words in [(m.sent_label, m.text) for m in conversation.messages if (m.direction or "").lower() == "received"] + [(m.sent_label, m.text) for m in conversation.new_received]:
        words = (words or "").strip()
        if words and (label, words) not in found:
            found.append((label, words))
    return found


async def already_counted(session: AsyncSession, contact_id: uuid.UUID, words: str | None, at: datetime) -> bool:
    """A reply activity with this text on that prospect within a day of ``at`` exists: one the events route posted, or one recorded under an older key."""
    text = (words or "").strip()
    if not text:
        return False
    return await session.scalar(
        select(_a.c.id).where(
            _a.c.contact_id == contact_id, _a.c.type == "linkedin", _a.c.created_at >= at - timedelta(days=1), _a.c.created_at < at + timedelta(days=2),
            _a.c.metadata["event"].astext == "reply_received", func.btrim(_a.c.content) == clip(text),
        ).limit(1)
    ) is not None  # fmt: skip


async def log_reply(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, words: str, at: datetime, key: str, *, history: bool) -> None:
    """A reply as history: they wrote it, so it isn't credited to the rep; no status change, no agent, no alert."""
    meta = {"event": "reply_received", "event_type": "reply_received", "channel": "linkedin", "via": VIA, "external_id": key, "approximate": True, "rep_user_id": str(rep_id)}
    await linkedin_touch.log(session, contact_id, None, clip(words), meta | ({"backfilled": True} if history else {}), at)


async def new_replies(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, received: list[tuple[str | None, str]], seen: datetime, now: datetime) -> list[tuple[datetime, str, str]]:
    """(at, text, key) of each received message that is new: it has a day, it is not in the future, and neither the key nor an activity says it was recorded."""
    new: list[tuple[datetime, str, str]] = []
    for label, words in received:
        day = labels.day_of(label, seen)
        if day is None or day > now.date():
            continue  # no day to put it on
        at = datetime.combine(day, time(12))
        key = key_of(rep_id, contact_id, day, words)
        if not await backfill.first_time(session, rep_id, contact_id, key, now) or await already_counted(session, contact_id, words, at):
            continue
        new.append((at, clip(words), key))
    return new


async def record(
    session: AsyncSession, rep: LinkedInSendRepRecord, contact: ProspectRecord, received: list[tuple[str | None, str]], seen: datetime, now: datetime, may_act: Callable[[], Awaitable[bool]],
) -> int:
    """Record the new ones; the newest fresh one runs the reply consequences once (unless a person already decided otherwise). Returns how many replies were recorded."""
    new = await new_replies(session, rep.user_id, contact.id, received, seen, now)
    fresh = sorted(item for item in new if (now - item[0]).days <= FRESH_DAYS)
    for at, words, key in (item for item in new if item not in fresh):
        await log_reply(session, rep.user_id, contact.id, words, at, key, history=True)
    if fresh:
        acts = await may_act()
        for at, words, key in fresh[:-1] if acts else fresh:
            await log_reply(session, rep.user_id, contact.id, words, at, key, history=True)  # older ones of this read: the history, no alert
        if acts:
            at, words, key = fresh[-1]
            from gtm.modules.linkedin_send import events  # events imports this module for already_counted

            await events._reply(session, contact, rep.user_id, key, words, at, now, via=VIA)
    rep.backfilled = (rep.backfilled or 0) + len(new)
    return len(new)
