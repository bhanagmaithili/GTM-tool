"""What a LinkedIn step does for one person (spec 31.12), from what's known about them and whoever would send it."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import column, select, table
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.settings import sending_on
from gtm.modules.outreach.models import ContactLinkedInLinkRecord
from gtm.modules.sequences.models import RunRecord, StepRecord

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
_tasks = table("tasks", column("id"), column("status"))
# sequences.vocabulary MANUAL_TASK: a LinkedIn step done by hand, as a task beside the campaign.
_BY_HAND = "manual_task"


async def request_open(session: AsyncSession, enrollment_id: uuid.UUID) -> bool:
    """This campaign's own connection request, done by hand, hasn't been sent yet: its task is still open."""
    found = await session.scalar(
        select(RunRecord.id).join(StepRecord, StepRecord.id == RunRecord.step_id).join(_tasks, _tasks.c.id == RunRecord.task_id)
        .where(RunRecord.enrollment_id == enrollment_id, RunRecord.outcome == _BY_HAND, StepRecord.linkedin_category == "connection", _tasks.c.status == "open").limit(1)
    )  # fmt: skip
    return found is not None


async def decide(session: AsyncSession, step: Any, contact_id: uuid.UUID, sender_id: uuid.UUID | None, *, logged_status: str | None = None, enrollment_id: uuid.UUID | None = None) -> str:
    """Draft it, make it a manual task, or the outcome it's skipped with.

    Someone Watchtower doesn't send for does every LinkedIn step by hand, as a task beside the campaign (spec 36.3), except a message to a pending invitation, which waits for the acceptance too.
    So does a message whose campaign's own connection request (``enrollment_id``) is still to be sent: a by-hand request doesn't hold the next step, so the message is decided before any invitation exists (Rakesh, 14 Nov 2026).
    """
    sending = await sending_on(session, sender_id)
    if not sending and not (ACCEPT_WAIT_ENABLED_FOR_MANUAL and step.linkedin_category != "connection"):
        return MANUAL
    status = await session.scalar(select(_l.status).where(_l.contact_id == contact_id, _l.user_id == sender_id)) if sender_id is not None else None
    # With no link yet, what someone logged on the contact still says they're connected.
    logged = (logged_status or "").lower()
    status = status or ("connected" if logged in LOGGED_CONNECTED else "pending" if logged == "sent" else "unknown")
    if not sending:
        # A pending invitation waits, and so does one this campaign is about to send; anyone else is done by hand, as a task beside the campaign.
        if status == "pending" or (status not in CONNECTED_OR_LATER and enrollment_id is not None and await request_open(session, enrollment_id)):
            return WAITING_ACCEPT
        return MANUAL
    if step.linkedin_category == "connection":
        return DRAFT if status in NEVER_ASKED else ALREADY_ASKED
    if status in CONNECTED_OR_LATER:
        return DRAFT
    return WAITING_ACCEPT if status == "pending" else NOT_CONNECTED
