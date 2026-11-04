"""Who a deal email copies: never the person sending it (Rakesh, 4 Nov 2026).

Sandeep Sinha is the AE and the SDR on some deals. The intro copies the AE, so his own emails came back to him as a cc.
Every copy list a deal email gets, from the agent, the AE added to an SDR's send, a rep's edit, or a sender who changed,
goes through without_sender. It takes off every address of the person sending: their login, each mailbox they've
connected, and each outreach inbox or send-as alias of theirs. The deal's other owner stays copied.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.senders import SDR_SENDS
from gtm.modules.mailboxes.models import connections as _connections
from gtm.modules.outreach.models import OutreachInboxRecord as _i
from gtm.platform.identity import UserRecord


async def own_addresses(session: AsyncSession, user_id: uuid.UUID | None) -> set[str]:
    """Every address that's this person's own, lower-cased. Including disconnected ones: it's still them."""
    if user_id is None:
        return set()
    login = await session.scalar(select(UserRecord.email).where(UserRecord.id == user_id))
    mailboxes = (await session.scalars(select(_connections.c.email_address).where(_connections.c.user_id == user_id))).all()
    inboxes = (await session.execute(select(_i.email, _i.send_as_address).where(_i.user_id == user_id))).all()
    found = [login, *mailboxes, *(address for row in inboxes for address in row)]
    return {address.strip().lower() for address in found if address and address.strip()}


async def without_sender(session: AsyncSession, sender_id: uuid.UUID | None, cc: Iterable[str] | None) -> list[str]:
    """The copy list in its order, once each, with nothing of the sender's on it."""
    own = await own_addresses(session, sender_id)
    kept = (address.strip().lower() for address in cc or [] if address and "@" in address)
    return list(dict.fromkeys(address for address in kept if address not in own))


async def for_deal(session: AsyncSession, deal: Any, key: str | None, sender_id: uuid.UUID | None, cc: Iterable[str] | None) -> list[str]:
    """An SDR's send copies the deal's AE (senders.SDR_SENDS), unless the AE is the one sending it."""
    wanted = list(cc or [])
    if key in SDR_SENDS and deal.assigned_to_id:
        if ae := await session.scalar(select(UserRecord.email).where(UserRecord.id == deal.assigned_to_id)):
            wanted.append(ae)
    return await without_sender(session, sender_id, wanted)
