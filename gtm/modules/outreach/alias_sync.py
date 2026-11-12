"""Mail about an alias, read by the main mailbox's own sync (spec 49.5): there's no second watch for an alias.

Each message the classic app's sync reads from a rep's main mailbox comes here first. One that belongs to one of their aliases is
handled as an outreach inbox's own would be (inbox_sync.handle), as that alias, and the classic app leaves it alone:

- Sent with the alias in From: our own send, already recorded, or one the rep sent by hand, which counts in that alias's manual sends.
- A bounce: the alias whose email it was, by the thread, else the alias named in the bounced message. Its pause is its own.
- Anything else: by Gmail's thread, else the To or Delivered-To address being the alias, else a sender last emailed from an alias.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from email.utils import getaddresses, parseaddr

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import MailMessage
from gtm.modules.outreach import inbox_sync
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import NOT_IN_USE
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, inbound

_d = OutreachDraftRecord
_i = OutreachInboxRecord


def _addresses(*values: str) -> list[str]:
    return [address.strip().lower() for _, address in getaddresses([value for value in values if value]) if address]


async def _by_thread(session: AsyncSession, aliases: dict[uuid.UUID, _i], thread_id: str | None) -> _i | None:
    if not thread_id:
        return None
    found = await session.scalar(select(_d.outreach_inbox_id).where(_d.outreach_inbox_id.in_(list(aliases)), _d.gmail_thread_id == thread_id, _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(1))
    return aliases.get(found) if found else None


async def _by_sender(session: AsyncSession, aliases: dict[uuid.UUID, _i], sender: str) -> _i | None:
    """Someone in the CRM whose latest outreach went from one of these aliases."""
    if not sender:
        return None
    contact = await session.scalar(select(ProspectRecord.id).where(func.lower(ProspectRecord.email) == sender).limit(1))
    if contact is None:
        return None
    last = await session.scalar(select(_d.outreach_inbox_id).where(_d.contact_id == contact, _d.outreach_inbox_id.is_not(None), _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(1))
    return aliases.get(last) if last else None


async def route(session: AsyncSession, user_id: uuid.UUID, message: MailMessage, through: uuid.UUID | None = None) -> _i | None:
    """Which of this person's aliases the message belongs to, if any. With ``through``, only the aliases of that one mailbox."""
    rows = (await session.scalars(select(_i).where(_i.user_id == user_id, _i.kind == "alias", _i.status.not_in(NOT_IN_USE), *((_i.send_via_inbox_id == through,) if through else ())))).all()
    if not rows:
        return None
    aliases = {row.id: row for row in rows}
    by_address = {(row.send_as_address or row.email).lower(): row for row in rows}
    sender = parseaddr(message.header("from"))[1].strip().lower()
    if "SENT" in message.labels:
        return by_address.get(sender)
    if inbound.is_bounce(sender, message.header("subject")):
        if found := await _by_thread(session, aliases, message.thread_id):
            return found
        text = message.text.lower()
        return next((row for address, row in by_address.items() if address in text), None)
    if sender in by_address:
        # Our own email, arriving at an address of this same mailbox: its sent copy is what counts.
        return None
    if found := await _by_thread(session, aliases, message.thread_id):
        return found
    for address in _addresses(message.header("to"), message.header("cc"), message.header("delivered-to"), message.header("x-original-to")):
        if address in by_address:
            return by_address[address]
    return await _by_sender(session, aliases, sender)


async def from_main_mailbox(session: AsyncSession, user_id: uuid.UUID, message: MailMessage, now: datetime) -> bool:
    """Handle it as its alias's, and say so, so the main mailbox's sync leaves it alone. Locks the alias, as the outreach sync does."""
    alias = await route(session, user_id, message)
    if alias is None:
        return False
    alias = await session.get(_i, alias.id, with_for_update=True, populate_existing=True)
    if alias is None:
        return False
    await inbox_sync.handle(session, alias, message, await engine.settings(session), now)
    alias.last_synced_at = now
    return True


async def of_inbox(session: AsyncSession, inbox: _i, message: MailMessage) -> _i | None:
    """An outreach inbox with its own Google login can carry aliases too. A message its sync reads that belongs to one of them is that
    alias's (its counts, its bounce pause), found the same way and locked. None when it's the inbox's own."""
    alias = await route(session, inbox.user_id, message, through=inbox.id)
    return await session.get(_i, alias.id, with_for_update=True, populate_existing=True) if alias is not None else None
