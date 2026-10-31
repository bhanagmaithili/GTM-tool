"""What a LinkedIn step does for one person (spec 31.12), from what's known about them and whoever would send it."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach.models import ContactLinkedInLinkRecord
from gtm.platform.identity import UserRecord

DRAFT, MANUAL = "draft", "manual"
CONNECTED_OR_LATER = frozenset({"connected", "messaged", "replied"})
NEVER_ASKED = frozenset({"none", "unknown"})
LOGGED_CONNECTED = frozenset({"connected", "accepted"})
ALREADY_ASKED, NOT_CONNECTED = "already_asked", "not_connected"
_l = ContactLinkedInLinkRecord


async def has_sender(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    return bool(user_id and await session.scalar(select(UserRecord.heyreach_sender_id).where(UserRecord.id == user_id)))


async def decide(session: AsyncSession, step: Any, contact_id: uuid.UUID, sender_id: uuid.UUID | None, *, logged_status: str | None = None) -> str:
    """Draft it, make it a manual task, or the outcome it's skipped with.

    Someone with no HeyReach sender does every LinkedIn step by hand, as a task beside the campaign rather than a step it waits for. Nothing moves someone from pending to connected until HeyReach's
    webhooks arrive, so a message waiting on an acceptance is a manual task too, rather than the spec's 14-day wait with nothing to end it.
    """
    if not await has_sender(session, sender_id):
        return MANUAL
    status = await session.scalar(select(_l.status).where(_l.contact_id == contact_id, _l.user_id == sender_id))
    # With no link yet, what someone logged on the contact still says they're connected.
    status = status or ("connected" if (logged_status or "").lower() in LOGGED_CONNECTED else "unknown")
    if step.linkedin_category == "connection":
        return DRAFT if status in NEVER_ASKED else ALREADY_ASKED
    if status in CONNECTED_OR_LATER:
        return DRAFT
    return MANUAL if status == "pending" else NOT_CONNECTED
