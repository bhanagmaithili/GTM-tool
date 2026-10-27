"""Integration keys: how a sender (the website form handler, a LinkedIn Lead Gen bridge) proves who it is.

A key is shown once when an admin creates it; only its SHA-256 is stored. It goes in the
``X-Beacon-Key`` header (or as a bearer token), and only lets its holder post leads.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select

from gtm.modules.intake.models import IntegrationKeyRecord
from gtm.platform.db import DbSession
from gtm.platform.errors import Unauthorized

PREFIX = "bk_"


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_key() -> tuple[str, str, str]:
    """The key to show once, the start of it to recognise it by, and what's stored."""
    raw = PREFIX + secrets.token_urlsafe(32)
    return raw, raw[:10], digest(raw)


async def sender(request: Request, session: DbSession) -> IntegrationKeyRecord:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    raw = (request.headers.get("x-beacon-key") or (token if scheme.lower() == "bearer" else "")).strip()
    if not raw.startswith(PREFIX):
        raise Unauthorized("Send the integration key in the X-Beacon-Key header. An admin creates one in Settings → Integrations.")
    key = await session.scalar(select(IntegrationKeyRecord).where(IntegrationKeyRecord.key_hash == digest(raw)))
    if key is None or key.revoked_at is not None:
        raise Unauthorized("That integration key isn't valid any more. An admin can create a new one in Settings → Integrations.")
    key.last_used_at = datetime.now(UTC)
    return key


Sender = Annotated[IntegrationKeyRecord, Depends(sender)]


def view(key: IntegrationKeyRecord, people: dict, options: list) -> dict:
    from gtm.modules.intake.service import channel_label

    creator = {"id": key.created_by_id, "name": people[key.created_by_id]} if key.created_by_id in people else None
    return {"id": key.id, "name": key.name, "channel": key.channel, "channel_label": channel_label(key.channel, options) or key.channel, "prefix": key.prefix,
            "created_by": creator, "created_at": key.created_at, "last_used_at": key.last_used_at, "revoked_at": key.revoked_at}  # fmt: skip
