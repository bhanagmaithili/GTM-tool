"""Finding a rep's send-as aliases by themselves (Rakesh, 4 Nov: "Alias auto-find"), so nobody has to pick them by hand.

When a rep connects or reconnects a mailbox, and once a day, the CRM reads Gmail's sendAs list through each mailbox they've connected (the
ones in Settings > Connections, on beacon.li or an outreach domain, and their outreach inboxes with a Google login of their own). Each
verified alias on an outreach domain that nobody uses yet is listed under My outreach inboxes as found (``INBOX_FOUND``). A found
alias sends nothing: it's never placed or chosen, no warm-up clock runs for it and the sender never turns it on. The rep turns it
on with one click (``aliases.add``, "Use this alias"), and only then does it warm up or send. One that leaves Gmail's list stops
being offered; nothing is deleted.
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError, text_of_signature
from gtm.modules.outreach import inbox_limits as limits, main_mailbox
from gtm.modules.outreach.aliases import ALIAS, _why_not, parent_token, parents, partnerships_off
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.vocabulary import INBOX_DISCONNECTED, INBOX_FOUND
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord, capabilities_for

_i = OutreachInboxRecord
GONE = "No longer an alias in your Gmail."


async def find(session: AsyncSession, user_id: uuid.UUID, gmail: Gmail, now: datetime) -> Counter:
    """List this rep's new usable aliases as found, under the mailbox Gmail lists each in. The caller commits."""
    counts: Counter = Counter()
    user = await session.get(UserRecord, user_id)
    mine = await parents(session, user_id) if user is not None and user.is_active else []
    readable = [parent for parent in mine if parent.readable]
    if user is None or not readable:
        counts["no_mailbox"] += 1
        return counts
    outreach = outreach_settings(await engine.settings(session))
    actor = Actor(user_id=user.id, email=user.email, name=user.name, role=user.role, capabilities=await capabilities_for(session, user.role, user.id))
    if not outreach["domains"] or partnerships_off(session, actor, outreach):
        counts["off"] += 1
        return counts
    lists, unread = [], set()
    for parent in readable:
        try:
            lists.append((parent, await gmail.send_as_list(await parent_token(session, gmail, user_id, parent, now))))
        except GmailError:
            counts["gmail_error"] += 1
            unread.add(parent.id)
    if not lists:
        return counts
    listed = {str(item).lower() for item in outreach["domains"]}
    taken = {email.lower() for email in (await session.scalars(select(_i.email).where(_i.status != INBOX_DISCONNECTED))).all()}
    theirs = {(row.send_as_address or row.email).lower(): row for row in (await session.scalars(select(_i).where(_i.user_id == user_id))).all()}
    usable = set()
    for parent, found in lists:
        for item in found:
            address = str(item.get("sendAsEmail") or "").strip().lower()
            if not address or address in usable or _why_not(address, item.get("verificationStatus") == "accepted", bool(item.get("isPrimary")), parent.email, listed, taken - {address}):
                continue
            usable.add(address)
            if address in theirs or address in taken:
                continue
            session.add(_i(
                id=uuid.uuid4(), user_id=user_id, email=address, domain=address.rpartition("@")[2], status=INBOX_FOUND, kind=ALIAS, send_via_mailbox_id=parent.via[0], send_via_inbox_id=parent.via[1],
                send_as_address=address, from_name=item.get("displayName") or None, signature=text_of_signature(item.get("signature")), warmup_started_at=now,
                created_at=now, updated_at=now, scopes=[],
            ))  # fmt: skip
            counts["found"] += 1
    for address, row in theirs.items():
        # One whose mailbox couldn't be read this time stays as it is.
        if row.status == INBOX_FOUND and address not in usable and limits.mailbox_of(row) not in unread:
            row.status, row.last_error, row.updated_at = INBOX_DISCONNECTED, GONE, now
            counts["gone"] += 1
    return counts


async def find_everyone(session: AsyncSession, gmail: Gmail, now: datetime) -> Counter:
    """The daily look, for everyone with a mailbox connected or an outreach inbox of their own. One rep's trouble doesn't stop the rest."""
    counts: Counter = Counter()
    connected = set((await session.scalars(select(main_mailbox._m.c.user_id).where(main_mailbox._m.c.is_active.is_(True)).distinct())).all())
    with_inboxes = set((await session.scalars(select(_i.user_id).where(_i.kind != ALIAS, _i.status != INBOX_DISCONNECTED).distinct())).all())
    for user_id in sorted(connected | with_inboxes, key=str):
        try:
            async with session.begin_nested():
                counts.update(await find(session, user_id, gmail, now))
        except Exception:
            counts["failed"] += 1
    await session.commit()
    return counts
