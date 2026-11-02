"""The token Watchtower sends with (spec 36.5). Signed with a key of its own, so it opens these routes and no others: nothing that reads a CRM session can read this."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt

from gtm.platform.config import get_settings

_SCOPE = "linkedin_send"
LIFETIME = timedelta(days=30)


def _key() -> str:
    return f"{get_settings().jwt_secret}:{_SCOPE}"


def issue(user_id: uuid.UUID, now: datetime) -> tuple[str, datetime]:
    expires = now + LIFETIME
    token = jwt.encode({"sub": str(user_id), "scope": _SCOPE, "iat": now.replace(tzinfo=timezone.utc), "exp": expires.replace(tzinfo=timezone.utc)}, _key(), algorithm=get_settings().jwt_algorithm)
    return token, expires


def read(token: str) -> uuid.UUID | None:
    """Whose token this is, or None."""
    try:
        claims = jwt.decode(token, _key(), algorithms=[get_settings().jwt_algorithm])
        return uuid.UUID(str(claims["sub"])) if claims.get("scope") == _SCOPE else None
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
