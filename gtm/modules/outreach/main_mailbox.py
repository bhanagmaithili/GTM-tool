"""The mailboxes a rep has connected, as an alias needs them (spec 49): whether each is connected and healthy, what Google let it do, and a working token.

An alias hangs off a parent mailbox: any mailbox the rep connected in Settings > Connections, on beacon.li or an outreach domain such as
beaconli.com (Rakesh, 12 Nov: "add aliases support for beaconli.com as well"). Each alias keeps the parent it was found in
(``send_via_mailbox_id``), is sent with that parent's token, and shares that parent's daily limit with its sibling aliases.

The classic app connects it and keeps its tokens in user_email_connections.token_data, sealed with the same key as ours (as
``{"_enc": "fernet", "data": ...}``). Only this module reads that column, and a token never leaves it except to call Gmail.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import Boolean, DateTime, String, Text, column, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail, GmailError
from gtm.platform.secrets import _cipher

SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SETTINGS_SCOPE = "https://www.googleapis.com/auth/gmail.settings.basic"
NEEDS_CONSENT = "Your main mailbox hasn't allowed the CRM to send and read its aliases yet. Allow sending, and Google asks you once."
RECONNECT_FIRST = "Reconnect your mailbox first."
_MARGIN = timedelta(minutes=5)
_ENC = "_enc"

_m = table(
    "user_email_connections", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("email_address", String), column("token_data", JSONB),
    column("last_error", Text), column("is_active", Boolean), column("connected_at", DateTime),
)  # fmt: skip


@dataclass(frozen=True)
class MainMailbox:
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    healthy: bool
    scopes: frozenset[str]

    @property
    def can_send_as(self) -> bool:
        return SEND_SCOPE in self.scopes and SETTINGS_SCOPE in self.scopes


def _open(value: Any) -> dict[str, Any]:
    if isinstance(value, dict) and value.get(_ENC) == "fernet" and isinstance(value.get("data"), str):
        cipher = _cipher()
        if cipher is None:
            return {}
        try:
            return json.loads(cipher.decrypt(value["data"].encode()))
        except Exception:
            return {}
    return dict(value or {})


def _close(value: dict[str, Any]) -> Any:
    cipher = _cipher()
    return {_ENC: "fernet", "data": cipher.encrypt(json.dumps(value, separators=(",", ":")).encode()).decode()} if cipher else value


def _healthy(row: Any, tokens: dict[str, Any]) -> bool:
    error = (row.last_error or "").lower()
    return bool(row.is_active and tokens.get("refresh_token") and not any(word in error for word in ("invalid_grant", "revoked", "reconnect")))


async def _rows(session: AsyncSession, user_id: uuid.UUID) -> list[Any]:
    """Their connected mailboxes, the first connected first."""
    return list((await session.execute(select(_m).where(_m.c.user_id == user_id, _m.c.is_active.is_(True)).order_by(_m.c.connected_at.asc().nullslast(), _m.c.id))).all())


async def _row(session: AsyncSession, user_id: uuid.UUID, mailbox_id: uuid.UUID | None = None) -> Any:
    """The connection an alias goes through: the one it was found in, and never another (a mailbox connected again keeps its record,
    as there's one per person and address). With no parent named, the first they connected."""
    rows = await _rows(session, user_id)
    if mailbox_id is None:
        return rows[0] if rows else None
    return next((row for row in rows if row.id == mailbox_id), None)


def _mailbox(row: Any, user_id: uuid.UUID) -> MainMailbox:
    tokens = _open(row.token_data)
    scopes = tokens.get("scopes") or str(tokens.get("scope") or "").split()
    return MainMailbox(id=row.id, user_id=user_id, email=str(row.email_address or "").lower(), healthy=_healthy(row, tokens), scopes=frozenset(scopes))


async def of(session: AsyncSession, user_id: uuid.UUID, mailbox_id: uuid.UUID | None = None) -> MainMailbox | None:
    """The mailbox an alias goes through (see ``_row``), or their first with none named. None when it isn't connected."""
    row = await _row(session, user_id, mailbox_id)
    return _mailbox(row, user_id) if row is not None else None


async def all_of(session: AsyncSession, user_id: uuid.UUID) -> list[MainMailbox]:
    """Every mailbox they've connected, the first connected first: each can carry aliases."""
    return [_mailbox(row, user_id) for row in await _rows(session, user_id)]


async def addresses(session: AsyncSession, mailbox_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Connection → its address, for saying which mailbox an alias sends through."""
    wanted = list({mailbox_id for mailbox_id in mailbox_ids if mailbox_id})
    if not wanted:
        return {}
    return {row.id: str(row.email_address or "").lower() for row in (await session.execute(select(_m.c.id, _m.c.email_address).where(_m.c.id.in_(wanted)))).all()}


async def access_token(session: AsyncSession, gmail: Gmail, user_id: uuid.UUID, now: datetime, mailbox_id: uuid.UUID | None = None) -> str:
    """A token for the mailbox an alias goes through (their first, with none named), refreshed and saved back as the classic app's sync does. GmailError(reconnect) when Google won't give one."""
    row = await _row(session, user_id, mailbox_id)
    tokens = _open(row.token_data) if row is not None else {}
    if row is None or not tokens.get("refresh_token"):
        raise GmailError(RECONNECT_FIRST, reconnect=True)
    expiry = None
    try:
        expiry = datetime.fromisoformat(str(tokens.get("expiry"))) if tokens.get("expiry") else None
    except ValueError:
        pass
    if expiry is not None and expiry.tzinfo is not None:
        expiry = expiry.astimezone(timezone.utc).replace(tzinfo=None)
    if tokens.get("token") and expiry is not None and expiry > now + _MARGIN:
        return str(tokens["token"])
    fresh = await gmail.refresh(str(tokens["refresh_token"]), now)
    tokens = {**tokens, "token": fresh.access_token, "expiry": fresh.expires_at.isoformat()}
    await session.execute(update(_m).where(_m.c.id == row.id).values(token_data=_close(tokens)))
    return fresh.access_token
