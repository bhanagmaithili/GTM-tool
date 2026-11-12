"""What a LinkedIn step does for one person (spec 31.12), from what's known about them and whoever would send it."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.settings import sending_on
from gtm.modules.outreach.models import ContactLinkedInLinkRecord

DRAFT, MANUAL = "draft", "manual"
CONNECTED_OR_LATER = frozenset({"connected", "messaged", "replied"})
NEVER_ASKED = frozenset({"none", "unknown"})
LOGGED_CONNECTED = frozenset({"connected", "accepted"})
ALREADY_ASKED, NOT_CONNECTED = "already_asked", "not_connected"
# A message that waits on an acceptance: it steps aside, and comes back when Watchtower reads that they accepted.
WAITING_ACCEPT = "waiting_accept"
# Ended after the invitation went unanswered too long (linkedin_send.not_accepted); shown as "Not accepted after 30 days".
NOT_ACCEPTED = "not_accepted"
# A message waits for the acceptance for a rep Watchtower doesn't send for too, rather than becoming a manual task (Rakesh, 12 Nov 2026). Connection steps stay manual.
ACCEPT_WAIT_ENABLED_FOR_MANUAL = True
_l = ContactLinkedInLinkRecord


async def decide(session: AsyncSession, step: Any, contact_id: uuid.UUID, sender_id: uuid.UUID | None, *, logged_status: str | None = None) -> str:
    """Draft it, make it a manual task, or the outcome it's skipped with.

    Someone Watchtower doesn't send for does every LinkedIn step by hand, as a task beside the campaign (spec 36.3), except a message to a pending invitation, which waits for the acceptance too.
    """
    sending = await sending_on(session, sender_id)
    if not sending and not (ACCEPT_WAIT_ENABLED_FOR_MANUAL and step.linkedin_category != "connection"):
        return MANUAL
    status = await session.scalar(select(_l.status).where(_l.contact_id == contact_id, _l.user_id == sender_id)) if sender_id is not None else None
    # With no link yet, what someone logged on the contact still says they're connected.
    logged = (logged_status or "").lower()
    status = status or ("connected" if logged in LOGGED_CONNECTED else "pending" if logged == "sent" else "unknown")
    if not sending:
        # Only a pending invitation waits; anyone else is done by hand, as a task beside the campaign.
        return WAITING_ACCEPT if status == "pending" else MANUAL
    if step.linkedin_category == "connection":
        return DRAFT if status in NEVER_ASKED else ALREADY_ASKED
    if status in CONNECTED_OR_LATER:
        return DRAFT
    return WAITING_ACCEPT if status == "pending" else NOT_CONNECTED
