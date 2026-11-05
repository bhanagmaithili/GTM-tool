"""How each connected mailbox is syncing, and the never-log list."""
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.mailboxes import privacy
from gtm.modules.mailboxes.models import NeverLogRecord, connections
from gtm.modules.mailboxes.schemas import (
    Mailbox,
    MailboxState,
    MyMailboxes,
    NeverLogCreate,
    NeverLogEntry,
    NeverLogList,
    PersonMailboxes,
    PersonState,
    TeamMailboxes,
)
from gtm.modules.meetings.repo import internal_domains
from gtm.platform.auth import Actor
from gtm.platform.domains import is_test_prospect
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

# The legacy app syncs every mailbox every 10 minutes; an hour with no sync means it has stalled.
BEHIND_AFTER = timedelta(hours=1)
# What Google says when it stops accepting a connection, and the legacy app's own wording for it.
_RECONNECT = re.compile(r"invalid_grant|expired or revoked|revoked|reconnect", re.IGNORECASE)
# A run that synced but skipped a few messages ("3 message(s) failed this run") is still syncing.
_PARTIAL = re.compile(r"^\d+ message\(s\) failed")
_ADDRESS = re.compile(r"^[^@\s]+@(?:[a-z0-9-]+\.)+[a-z]{2,}$")
_DOMAIN = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$")
_ATTENTION = frozenset({"reconnect", "error", "behind"})


def _state(row, now: datetime) -> MailboxState:
    error = row.last_error or ""
    if _RECONNECT.search(error):
        return "reconnect"
    if not row.is_active:
        return "disconnected"
    if error and not _PARTIAL.match(error):
        return "error"
    if row.last_sync_epoch is None:
        return "starting"
    if now - datetime.fromtimestamp(row.last_sync_epoch, UTC) > BEHIND_AFTER:
        return "behind"
    return "connected" if row.backfill_completed else "catching_up"


def _person_state(mailboxes: list[Mailbox]) -> PersonState:
    if any(m.state in _ATTENTION for m in mailboxes):
        return "attention"
    return "ok" if any(m.state != "disconnected" for m in mailboxes) else "none"


async def _mailboxes(session: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Mailbox]]:
    c = connections.c
    rows = (await session.execute(
        select(c.id, c.user_id, c.email_address, c.last_sync_epoch, c.backfill_completed, c.last_error, c.is_active, c.connected_at)
        .where(c.user_id.in_(user_ids)).order_by(c.user_id, c.connected_at.asc().nullslast(), c.id)
    )).all() if user_ids else []  # fmt: skip
    now = datetime.now(UTC)
    found: dict[uuid.UUID, list[Mailbox]] = defaultdict(list)
    for row in rows:
        mine = found[row.user_id]
        # Outbound email goes from the earliest-connected active mailbox (the legacy app's "primary").
        primary = row.is_active and not any(m.primary for m in mine)
        mine.append(Mailbox(
            id=row.id, address=row.email_address, state=_state(row, now), primary=primary,
            last_synced_at=datetime.fromtimestamp(row.last_sync_epoch, UTC) if row.last_sync_epoch else None,
            history_done=bool(row.backfill_completed), last_error=row.last_error, connected_at=row.connected_at,
        ))  # fmt: skip
    return found


async def mine(session: AsyncSession, actor: Actor) -> MyMailboxes:
    boxes = (await _mailboxes(session, [actor.user_id])).get(actor.user_id, [])
    private = await privacy.is_unsynced(session, actor.user_id)  # skipped on purpose, so never "needs you" or "behind"
    return MyMailboxes(state="ok" if private else _person_state(boxes), mailboxes=boxes, kept_private=private)


_ORDER = {"none": 0, "attention": 1, "ok": 2}


async def team(session: AsyncSession, actor: Actor) -> TeamMailboxes:
    if not actor.can("view_team_mailboxes"):
        raise Forbidden("The team's mailboxes are for admins and whoever can manage the team.")
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)))).all()
    boxes = await _mailboxes(session, [u.id for u in users])
    people = [PersonMailboxes(id=u.id, name=u.name or u.email, email=u.email, role=u.role, state=_person_state(boxes.get(u.id, [])),
                              mailboxes=boxes.get(u.id, [])) for u in users]  # fmt: skip
    people.sort(key=lambda p: (_ORDER[p.state], p.name.lower()))
    states = [p.state for p in people]
    return TeamMailboxes(people=people, connected=states.count("ok"), attention=states.count("attention"), missing=states.count("none"))


def _entry(row: NeverLogRecord, names: dict[uuid.UUID, str]) -> NeverLogEntry:
    return NeverLogEntry(id=row.id, value=row.value, kind="address" if "@" in row.value else "domain", everyone=row.user_id is None,
                         added_by=names.get(row.created_by_id) if row.created_by_id else None, created_at=row.created_at)  # fmt: skip


async def never_log(session: AsyncSession, actor: Actor) -> NeverLogList:
    rows = (await session.scalars(
        select(NeverLogRecord).where((NeverLogRecord.user_id.is_(None)) | (NeverLogRecord.user_id == actor.user_id)).order_by(NeverLogRecord.value)
    )).all()  # fmt: skip
    ids = {r.created_by_id for r in rows if r.created_by_id}
    names = {u.id: u.name or u.email for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return NeverLogList(everyone=[_entry(r, names) for r in rows if r.user_id is None], mine=[_entry(r, names) for r in rows if r.user_id is not None],
                        can_edit_everyone=actor.can("view_team_mailboxes"))  # fmt: skip


async def normalized(session: AsyncSession, raw: str) -> str:
    """An address or domain as the sync compares it, or a 422 saying what to enter instead."""
    value = raw.strip().lower().removeprefix("mailto:").lstrip("@").removeprefix("www.")
    if not (_ADDRESS.match(value) or _DOMAIN.match(value)):
        raise Unprocessable("Enter an email address (someone@firm.com) or a domain (firm.com).")
    domain = value.rpartition("@")[2]
    if not is_test_prospect(value) and any(domain == d or domain.endswith(f".{d}") for d in await internal_domains(session)):
        raise Unprocessable("Email between teammates is never logged anyway.")
    return value


async def add_never_log(session: AsyncSession, actor: Actor, body: NeverLogCreate) -> NeverLogEntry:
    if body.everyone and not actor.can("view_team_mailboxes"):
        raise Forbidden("The list for everyone's mailbox is for admins and whoever can manage the team. Add it to your own list instead.")
    row = NeverLogRecord(value=await normalized(session, body.value), user_id=None if body.everyone else actor.user_id, created_by_id=actor.user_id)
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Conflict(f"{row.value} is already on that list.") from exc
    await session.refresh(row)
    return _entry(row, {actor.user_id: actor.name or actor.email})


async def remove_never_log(session: AsyncSession, actor: Actor, entry_id: uuid.UUID) -> None:
    row = await session.get(NeverLogRecord, entry_id)
    if row is None or (row.user_id is not None and row.user_id != actor.user_id):
        raise NotFound("That entry isn't on your lists.")
    if row.user_id is None and not actor.can("view_team_mailboxes"):
        raise Forbidden("The list for everyone's mailbox is for admins and whoever can manage the team.")
    await session.delete(row)
    await session.commit()
