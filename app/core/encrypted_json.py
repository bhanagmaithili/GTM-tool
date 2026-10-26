"""
Encryption at rest for stored Google OAuth tokens.

`EncryptedJSON` / `EncryptedJSONB` stand in for the JSON column types that
hold OAuth token payloads (user_email_connections.token_data and the
workspace_settings *_token_data columns). Those payloads carry long-lived
refresh tokens, i.e. live mailbox/calendar/Drive access, so a database dump or
a logged row should not hand them out.

* TOKEN_ENCRYPTION_KEY unset → values are stored exactly as before.
* Key set → every write stores ``{"_enc": "fernet", "data": "<token>"}`` and
  reads decrypt it. Rows written before the key existed are plain dicts and
  are returned as they are; they get encrypted the next time they're saved.
* The database column stays JSON/JSONB, so no migration is needed, and every
  caller keeps assigning and reading plain dicts.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any, Optional

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

from app.config import settings

logger = logging.getLogger(__name__)

_MARKER = "_enc"
_SCHEME = "fernet"


@lru_cache(maxsize=8)
def _cipher_for(raw_keys: str) -> Optional[MultiFernet]:
    keys = [key.strip() for key in raw_keys.split(",") if key.strip()]
    if not keys:
        return None
    # The first key encrypts; every key is tried on decrypt (rotation).
    return MultiFernet([Fernet(key.encode()) for key in keys])


def _cipher() -> Optional[MultiFernet]:
    """The configured cipher, or None when encryption is off or the key is unusable."""
    try:
        return _cipher_for(settings.TOKEN_ENCRYPTION_KEY or "")
    except (ValueError, TypeError):
        # A malformed key must never take queries (or startup) down. Writes fall
        # back to plaintext — the pre-encryption behaviour — and startup logs
        # token_key_problem() so the mistake is visible.
        return None


def token_key_problem() -> Optional[str]:
    """Why TOKEN_ENCRYPTION_KEY can't be used, or None when it is fine or unset."""
    raw = settings.TOKEN_ENCRYPTION_KEY or ""
    if not raw.strip():
        return None
    try:
        _cipher_for(raw)
    except (ValueError, TypeError):
        return (
            "TOKEN_ENCRYPTION_KEY is not a valid Fernet key (32 url-safe base64 bytes) — "
            "OAuth tokens are being stored in plaintext."
        )
    return None


def _is_encrypted(value: Any) -> bool:
    return isinstance(value, dict) and value.get(_MARKER) == _SCHEME and isinstance(value.get("data"), str)


def encrypt_token_payload(value: Any) -> Any:
    if value is None or _is_encrypted(value):
        return value
    cipher = _cipher()
    if cipher is None:
        return value
    plaintext = json.dumps(value, separators=(",", ":")).encode()
    return {_MARKER: _SCHEME, "data": cipher.encrypt(plaintext).decode()}


def decrypt_token_payload(value: Any) -> Any:
    if not _is_encrypted(value):
        return value
    cipher = _cipher()
    if cipher is not None:
        try:
            return json.loads(cipher.decrypt(value["data"].encode()))
        except (InvalidToken, ValueError):
            pass
    # Raising here would break every query that loads the row (connection
    # lists, settings pages). An empty payload reads as "not connected", so the
    # UI asks for a reconnect instead.
    logger.error(
        "A stored OAuth token could not be decrypted with TOKEN_ENCRYPTION_KEY; "
        "treating that connection as disconnected."
    )
    return {}


class EncryptedJSON(TypeDecorator):
    """A JSON column whose value is Fernet-encrypted when TOKEN_ENCRYPTION_KEY is set."""

    impl = JSON
    cache_ok = True
    # Mirror plain JSON, which persists Python None as JSON null; a
    # TypeDecorator would otherwise switch that to SQL NULL.
    should_evaluate_none = True

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        return encrypt_token_payload(value)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        return decrypt_token_payload(value)


class EncryptedJSONB(EncryptedJSON):
    """JSONB flavour, for columns created as JSONB."""

    impl = JSONB
    cache_ok = True
