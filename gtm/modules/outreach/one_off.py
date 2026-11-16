"""One email to one person, written by the rep on their page, from an outreach inbox or alias of the rep's choosing (Rakesh, 12 Nov).

The email box on a prospect always went from the rep's own mailbox, and that stays the default. This is the other choice: one of
the rep's own outreach identities that can send today. It counts against that inbox's day as an email sent from it by hand does
(and against the limit its aliases share), goes at once, and lands on the person's timeline. Someone on a live deal still hears
only from the rep's own mailbox, and an inbox that is warming up, paused or disconnected is never offered.
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, build_raw
from gtm.modules.outreach import alias_send, inbox_limits as limits, own_mailbox, touches
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, SEND_GAP_MINUTES
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, is_test_lead, may_reach

_i = OutreachInboxRecord
EVENT = "email_sent_one_off"
LIVE_DEAL = "They're on a live deal, so this goes from your own mailbox."
CANT_BE_EMAILED = "Their address can't be sent to from an outreach inbox: it isn't graded A or B, it bounced, or they asked not to be contacted."
USED_UP = "Today's limit on this inbox is used up."


class OneOffFrom(BaseModel):
    """One of the rep's outreach identities a one-off email can go from."""

    inbox_id: uuid.UUID
    email: str
    kind: str = Field(description="mailbox: its own Google login. alias: a send-as alias.")
    left_today: int
    usable: bool
    reason: str | None = Field(None, description="Why it can't be chosen now, shown beside it.")
    signature: str | None = None


class OneOffOptions(BaseModel):
    own_only: str | None = Field(None, description="Why there's no choice for this person: it goes from the rep's own mailbox.")
    choices: list[OneOffFrom] = Field(default_factory=list)


class OneOffSend(BaseModel):
    inbox_id: uuid.UUID
    contact_id: uuid.UUID
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)


class OneOffSent(BaseModel):
    from_email: str
    left_today: int


async def _stays_own(session: AsyncSession, contact: ProspectRecord) -> str | None:
    if await own_mailbox.on_live_deals(session, [contact.id]):
        return LIVE_DEAL
    return None if rules.can_be_emailed(contact) else CANT_BE_EMAILED


async def options(session: AsyncSession, actor: Actor, contact_id: uuid.UUID, now: datetime) -> OneOffOptions:
    """What this rep can send a one-off from, besides their own mailbox. Only identities that can send today: never one warming up, paused or disconnected."""
    contact = await session.get(ProspectRecord, contact_id)
    if contact is None:
        raise NotFound("That person isn't there any more.")
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await limits.days_for(session, conf, now, [actor.user_id])
    mine = (await session.scalars(select(_i).where(_i.user_id == actor.user_id).order_by(_i.email))).all()
    able = [inbox for inbox in mine if inbox.status == INBOX_ACTIVE and limits.cap_today(inbox, outreach, now) > 0]
    if not able:
        return OneOffOptions()
    if why := await _stays_own(session, contact):
        return OneOffOptions(own_only=why)
    choices = []
    for inbox in able:
        left = max(limits.room_with_mailbox(inbox, mine, outreach, now, today), 0)
        choices.append(OneOffFrom(
            inbox_id=inbox.id, email=inbox.send_as_address or inbox.email, kind="alias" if limits.is_alias(inbox) else "mailbox", left_today=left, usable=left > 0, reason=None if left > 0 else USED_UP, signature=inbox.signature,
        ))  # fmt: skip
    return OneOffOptions(choices=choices)


async def send(session: AsyncSession, actor: Actor, gmail: Gmail, body: OneOffSend, now: datetime) -> OneOffSent:
    """Send it now from the chosen identity. Counted on that inbox's day before Gmail is asked, and given back if Gmail doesn't take it."""
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    contact = await session.get(ProspectRecord, body.contact_id)
    if contact is None or not (contact.email or "").strip():
        raise Unprocessable("Not sent: they have no email address.")
    if not may_reach(contact.email) or is_test_lead(contact):
        raise Unprocessable(f"Not sent: {BLOCKED_NOTE}")
    if why := await _stays_own(session, contact):
        raise Unprocessable(f"Not sent: {why}")
    inbox = await session.get(_i, body.inbox_id, with_for_update=True, populate_existing=True)
    if inbox is None or inbox.user_id != actor.user_id:
        raise Unprocessable("Not sent: that isn't one of your outreach inboxes.")
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await limits.days_for(session, conf, now, [actor.user_id])
    limits.roll(inbox, today)
    if inbox.status != INBOX_ACTIVE or limits.cap_today(inbox, outreach, now) <= 0:
        raise Unprocessable("Not sent: that inbox can't send today.")
    mine = (await session.scalars(select(_i).where(_i.user_id == actor.user_id))).all()
    if limits.room_with_mailbox(inbox, mine, outreach, now, today) <= 0:
        raise Unprocessable(f"Not sent: {USED_UP}")
    from_email, to = inbox.send_as_address or inbox.email, contact.email.strip()
    owner = await session.get(UserRecord, actor.user_id)
    words = "\n\n".join(part for part in (body.body.strip(), inbox.signature) if part)
    try:
        token = await limits.access_token(session, gmail, inbox, now)
        if limits.is_alias(inbox) and not await alias_send.accepted(gmail, token, from_email):
            raise Unprocessable(f"Not sent: {alias_send.REFUSED} ({from_email}). Fix it in Gmail under Settings > Accounts > Send mail as.")
        taken = await gmail.send(token, build_raw(from_email=from_email, from_name=inbox.from_name or (owner.name if owner else None), to=to, subject=body.subject.strip(), body=words), None)
    except GmailError as error:
        if error.reconnect:
            limits.lost_grant(inbox, str(error), now)
        else:
            inbox.last_error = str(error)
        await session.commit()
        raise Unprocessable(f"Not sent: {error}") from None
    # It's gone. A one-off counts as one sent from this inbox by hand, and the next campaign email keeps its gap after it.
    inbox.sent_today_manual += 1
    inbox.next_send_at, inbox.last_error, inbox.updated_at = max(inbox.next_send_at or now, now + timedelta(minutes=random.randint(*SEND_GAP_MINUTES))), None, now
    gmail_id = str(taken.get("id") or "") or None
    try:
        rfc = await gmail.rfc_message_id(token, gmail_id) if gmail_id else None
    except GmailError:
        rfc = None
    await touches.log_email(
        session, contact_id=contact.id, by=actor.user_id, source="manual", content=words, subject=body.subject.strip(), sender=from_email, to=to, message_id=rfc,
        metadata={"event": EVENT, "event_type": EVENT, "inbox_id": str(inbox.id), "gmail_id": gmail_id, "thread_id": taken.get("threadId")}, now=now,
    )  # fmt: skip
    left = max(limits.room_with_mailbox(inbox, mine, outreach, now, today), 0)
    await session.commit()
    return OneOffSent(from_email=from_email, left_today=left)


async def heard_one(session: AsyncSession, inbox: OutreachInboxRecord, contact_id: uuid.UUID) -> bool:
    """Whether this inbox sent this person a one-off, so their reply to it is taken in as a reply to a campaign email is."""
    acts = touches.activities
    return await session.scalar(select(acts.c.id).where(acts.c.contact_id == contact_id, acts.c.type == "email", acts.c.metadata["event"].astext == EVENT, acts.c.metadata["inbox_id"].astext == str(inbox.id)).limit(1)) is not None


async def sent_here(session: AsyncSession, gmail_id: str | None) -> bool:
    """Whether this sent message is a one-off the CRM sent itself, so reading the inbox doesn't count it a second time."""
    if not gmail_id:
        return False
    acts = touches.activities
    return await session.scalar(select(acts.c.id).where(acts.c.type == "email", acts.c.metadata["event"].astext == EVENT, acts.c.metadata["gmail_id"].astext == gmail_id).limit(1)) is not None
