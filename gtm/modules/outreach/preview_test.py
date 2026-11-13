"""Send test email, from the sequence editor's preview (Rakesh, 13 Nov): "it sends the email, as written for that prospect, to the logged-in
rep's own email, never to the prospect. This is to enable A/B testing."

There is no recipient to give: it always goes to the address of whoever pressed it. It is not a draft and not in a campaign, so it is not
on the prospect's timeline, moves none of an inbox's counts, and touches no suppression, cool-down or "has heard from". It goes from the
rep's own mailbox unless they choose one of their outreach inboxes or aliases, to see it from the real sender; one that is warming up,
paused or disconnected can't send a test, as with the inbox's own test email (inboxes.send_test).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, build_raw, with_signature
from gtm.modules.outreach import alias_send, inbox_limits as limits, main_mailbox, own_mailbox
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_WARMING
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.outbound import BLOCKED_NOTE, may_reach
from gtm.platform.secrets import unseal

_i = OutreachInboxRecord
NO_OWN = "Your own mailbox isn't connected for sending. Connect it in Settings > Connections, or choose one of your outreach inboxes."


class TestFrom(BaseModel):
    """An address of the rep's a test email can go from."""

    inbox_id: uuid.UUID | None = Field(description="Empty: the rep's own mailbox.")
    email: str
    kind: Literal["own", "mailbox", "alias"]


class TestSent(BaseModel):
    to: str
    sent_from: str
    sent: int = Field(description="How many emails went: two when the step has an A and a B.")


def _can_test(inbox: OutreachInboxRecord) -> bool:
    return inbox.status == INBOX_ACTIVE and bool(limits.is_alias(inbox) or unseal(inbox.oauth_refresh_token))


async def choices(session: AsyncSession, actor: Actor) -> list[TestFrom]:
    """Where this rep's test can go from: their own mailbox first, then their outreach inboxes and aliases that can send."""
    found = []
    main = await main_mailbox.of(session, actor.user_id)
    if main is not None and main.healthy and main_mailbox.SEND_SCOPE in main.scopes:
        found.append(TestFrom(inbox_id=None, email=main.email, kind="own"))
    for inbox in (await session.scalars(select(_i).where(_i.user_id == actor.user_id).order_by(_i.email))).all():
        if _can_test(inbox):
            found.append(TestFrom(inbox_id=inbox.id, email=inbox.send_as_address or inbox.email, kind="alias" if limits.is_alias(inbox) else "mailbox"))
    return found


async def send(session: AsyncSession, actor: Actor, gmail: Gmail, mails: list[tuple[str, str, str]], *, from_inbox_id: uuid.UUID | None, about: str, now: datetime) -> TestSent:
    """``mails``: (label, subject, words), one or an A and a B. Each goes to the rep's own address, marked with its label, with ``about`` as its first line."""
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    me = await session.get(UserRecord, actor.user_id)
    to = (me.email if me else actor.email or "").strip()
    if not to:
        raise Unprocessable("You have no email address to send a test to.")
    if not may_reach(to):
        raise Unprocessable(BLOCKED_NOTE)
    inbox = None
    try:
        if from_inbox_id is None:
            main = await main_mailbox.of(session, actor.user_id)
            if main is None or not main.healthy or main_mailbox.SEND_SCOPE not in main.scopes:
                raise Unprocessable(NO_OWN)
            token = await main_mailbox.access_token(session, gmail, actor.user_id, now)
            sent_from, from_name = main.email, me.name if me else None
            signature = (await own_mailbox.main_signatures(session, [actor.user_id])).get(actor.user_id)
        else:
            inbox = await session.get(_i, from_inbox_id)
            if inbox is None or inbox.user_id != actor.user_id:
                raise Unprocessable("A test goes from one of your own inboxes.")
            if inbox.status == INBOX_WARMING:
                ready = limits.ready_from(inbox)
                raise Unprocessable(f"It's warming up, so nothing goes from it through the CRM until {ready:%b} {ready.day}.")
            if not _can_test(inbox):
                raise Unprocessable("It can't send right now. Connect it again, or ask an admin to resume it.")
            token = await limits.access_token(session, gmail, inbox, now)
            sent_from, from_name, signature = inbox.send_as_address or inbox.email, inbox.from_name or (me.name if me else None), inbox.signature
            if limits.is_alias(inbox) and not await alias_send.accepted(gmail, token, sent_from):
                raise Unprocessable(f"{alias_send.REFUSED} ({sent_from}). Fix it in Gmail under Settings > Accounts > Send mail as.")
        for label, subject, words in mails:
            await gmail.send(token, build_raw(from_email=sent_from, from_name=from_name, to=to, subject=f"[{label}] {subject}", body=with_signature(f"{about}\n\n{words.strip()}", signature)), None)
    except GmailError as error:
        if error.reconnect and inbox is not None:
            limits.lost_grant(inbox, str(error), now)
        await session.commit()
        raise Unprocessable(str(error)) from None
    # Nothing is counted and nothing is logged: it's no draft and no campaign, and it went to nobody in the CRM.
    await session.commit()
    return TestSent(to=to, sent_from=sent_from, sent=len(mails))
