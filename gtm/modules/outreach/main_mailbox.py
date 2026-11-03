"""A rep's main beacon.li mailbox, as an alias needs it (spec 49): whether it's connected and healthy, what Google let it do, and a working token.

The classic app connects it and keeps its tokens in user_email_connections.token_data, sealed with the same key as ours (as
``{"_enc": "fernet", "data": ...}``). Only this module reads that column, and a token never leaves it except to call Gmail.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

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


async def _row(session: AsyncSession, user_id: uuid.UUID) -> Any:
    return (await session.execute(select(_m).where(_m.c.user_id == user_id, _m.c.is_active.is_(True)).order_by(_m.c.connected_at.asc().nullslast(), _m.c.id).limit(1))).first()


async def of(session: AsyncSession, user_id: uuid.UUID) -> MainMailbox | None:
    """Their main mailbox, or None when they've none connected."""
    row = await _row(session, user_id)
    if row is None:
        return None
    tokens = _open(row.token_data)
    scopes = tokens.get("scopes") or str(tokens.get("scope") or "").split()
    return MainMailbox(id=row.id, user_id=user_id, email=str(row.email_address or "").lower(), healthy=_healthy(row, tokens), scopes=frozenset(scopes))


async def access_token(session: AsyncSession, gmail: Gmail, user_id: uuid.UUID, now: datetime) -> str:
    """A token for their main mailbox, refreshed and saved back as the classic app's sync does. GmailError(reconnect) when Google won't give one."""
    row = await _row(session, user_id)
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
