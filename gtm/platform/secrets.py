"""Secrets the CRM keeps in its own columns, sealed with the same key and scheme as the classic app's OAuth tokens.

With no key set they're kept as they came, as OAuth tokens are, and startup already warns about that.
"""
from __future__ import annotations

import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from gtm.platform.config import get_settings

logger = logging.getLogger(__name__)
_PREFIX = "fernet:"


def _cipher() -> MultiFernet | None:
    keys = [key.strip() for key in (get_settings().token_encryption_key or "").split(",") if key.strip()]
    if not keys:
        return None
    try:
        return MultiFernet([Fernet(key.encode()) for key in keys])
    except (ValueError, TypeError):
        logger.error("TOKEN_ENCRYPTION_KEY isn't a valid Fernet key, so secrets are stored as they came.")
        return None


def seal(value: str) -> str:
    cipher = _cipher()
    return f"{_PREFIX}{cipher.encrypt(value.encode()).decode()}" if cipher else value


def unseal(value: str | None) -> str | None:
    """The secret, or None if it can't be read: that reads as "not set", so someone sets it again rather than a page breaking."""
    if not value or not value.startswith(_PREFIX):
        return value
    cipher = _cipher()
    if cipher is None:
        logger.error("A sealed secret can't be read without TOKEN_ENCRYPTION_KEY.")
        return None
    try:
        return cipher.decrypt(value[len(_PREFIX) :].encode()).decode()
    except InvalidToken:
        logger.error("A sealed secret couldn't be read with TOKEN_ENCRYPTION_KEY.")
        return None
