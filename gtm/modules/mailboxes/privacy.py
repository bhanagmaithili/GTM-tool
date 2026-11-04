"""Private mailboxes (Rakesh, 4 Nov: "Map only, hide content"; "show a thread only to people on that email").

A mailbox maps an email to its deal and account; nobody is told about a thread they weren't on. The private ones
(``private_mailboxes``, one row, seeded by migration 284 with Rakesh and John) still sync, but only to map: their mail
shows to its owner as it always has, and to everyone else as a stub (``STUB``, the date and the CRM people on it),
never its subject, body, summary or files. It never rings a bell but its owner's, and no AI reads it. Engagement
(last touch, Gone quiet) still counts it, since that's the mapping. Rows read before this get the same rule when
they're read; nothing here deletes or rewrites one. Adding or removing someone is a one-line migration.
"""
from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import DateTime, Integer, String, and_, case, column, exists, false, func, not_, or_, select, table, true
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import ColumnElement

from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.identity import UserRecord

STUB = "Email from a private mailbox"
NOBODY = uuid.UUID(int=0)  # whose view the AI reads with: no mailbox's owner, so it gets every private email as a stub
REPLY_ALERT = "reply_received"
REPLY_KEY = "alert:reply:"  # gtm.modules.alerts.replies: the key is this plus the reply's Message-ID.

_activities = table("activities", column("email_message_id", String), column("email_from", String), column("email_to", String),
                    column("email_cc", String), column("metadata", JSONB))  # fmt: skip
_connections = table("user_email_connections", column("user_id", UUID(as_uuid=True)), column("email_address", String))


class PrivateMailboxesRecord(Base):
    __tablename__ = "private_mailboxes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    user_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[Any] = mapped_column(DateTime, server_default=func.now())


async def private_users(session: AsyncSession) -> set[uuid.UUID]:
    row = await session.get(PrivateMailboxesRecord, 1)
    found = set()
    for value in (row.user_ids if row is not None else None) or []:
        try:
            found.add(uuid.UUID(str(value)))
        except ValueError:
            continue
    return found


async def is_private(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    return user_id is not None and user_id in await private_users(session)


def for_ai(actor: Actor) -> Actor:
    """The person the AI works for, seen as nobody's mailbox: it reads a private email as the stub, theirs too."""
    return dataclasses.replace(actor, user_id=NOBODY)


def synced_by(meta: Any) -> ColumnElement:
    """Whose mailbox logged an activity ('' for anything no mailbox logged). ``meta``: the activities.metadata column."""
    return func.coalesce(meta["synced_by_user_id"].as_string(), "")


async def content_kept(session: AsyncSession, meta: Any, viewer_id: uuid.UUID | None = None) -> ColumnElement:
    """For an activities query: leave out mail a private mailbox logged, unless it's the viewer's own. Without a viewer
    (anything an AI reads, or that more than one person sees) it's left out whoever's it is."""
    hidden = [str(u) for u in await private_users(session) if u != viewer_id]
    return synced_by(meta).notin_(hidden) if hidden else true()


async def masked(session: AsyncSession, meta: Any, value: Any, viewer_id: uuid.UUID | None = None) -> ColumnElement:
    """For a column of what an email says (subject, body, summary): NULL where a private mailbox logged it and it isn't the
    viewer's, so the row still counts (a touch, a reply) without saying anything."""
    hidden = [str(u) for u in await private_users(session) if u != viewer_id]
    return case((synced_by(meta).in_(hidden), None), else_=value) if hidden else value


def stubbed(meta: Any, private: Iterable[uuid.UUID], viewer_id: uuid.UUID | None) -> bool:
    """For a row already read: whether the viewer gets only the stub (``meta``: the row's metadata dict)."""
    owner = (meta or {}).get("synced_by_user_id") if isinstance(meta, dict) else None
    return bool(owner) and owner in {str(u) for u in private} and owner != str(viewer_id)


def on_the_email(a: Any, addresses: set[str]) -> ColumnElement:
    """Any of these addresses in the email's From, To or Cc."""
    if not addresses:
        return false()
    people = func.lower(func.concat_ws(",", a.c.email_from, a.c.email_to, a.c.email_cc))
    return or_(*(func.strpos(people, address) > 0 for address in sorted(addresses)))


async def addresses_of(session: AsyncSession, user_id: uuid.UUID) -> set[str]:
    """Their CRM address and the mailbox they connected, lower-cased."""
    found = {await session.scalar(select(UserRecord.email).where(UserRecord.id == user_id))}
    found.update((await session.scalars(select(_connections.c.email_address).where(_connections.c.user_id == user_id))).all())
    return {a.strip().lower() for a in found if a and a.strip()}


async def users_on(session: AsyncSession, people: Iterable[str | None]) -> set[uuid.UUID]:
    """The CRM users at any of these addresses (their own, or the mailbox they connected)."""
    wanted = {p.strip().lower() for p in people if p and p.strip()}
    if not wanted:
        return set()
    found = set((await session.scalars(select(UserRecord.id).where(func.lower(UserRecord.email).in_(wanted)))).all())
    found.update((await session.scalars(select(_connections.c.user_id).where(func.lower(_connections.c.email_address).in_(wanted)))).all())
    return found


async def reply_alert_shown(session: AsyncSession, n: Any, viewer_id: uuid.UUID) -> ColumnElement:
    """For a notifications query (``n``: the table): a "replied" alert about mail a mailbox logged shows only to someone
    on that email through a mailbox that isn't private, or whose mailbox logged it. Campaign replies (Instantly, the
    outreach inboxes) aren't anyone's mailbox and show as before."""
    a = _activities
    private = [str(u) for u in await private_users(session) if u != viewer_id]
    copies = select(a.c.email_message_id).where(a.c.email_message_id == func.substr(n.c.dedup_key, len(REPLY_KEY) + 1), synced_by(a.c.metadata) != "")
    on_it = on_the_email(a, await addresses_of(session, viewer_id))
    theirs = copies.where(or_(synced_by(a.c.metadata) == str(viewer_id), and_(on_it, synced_by(a.c.metadata).notin_(private)) if private else on_it))
    about_mail = and_(n.c.type == REPLY_ALERT, func.coalesce(n.c.dedup_key, "").startswith(REPLY_KEY))
    return not_(and_(about_mail, exists(copies), ~exists(theirs)))
