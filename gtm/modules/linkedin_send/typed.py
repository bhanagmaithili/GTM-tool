"""A LinkedIn message a rep typed in the window and pressed Send on. Only a Watchtower that still sends (0.3.8 or older) sends it; 0.3.9 and later only reads, so the rep sends by hand and presses Mark sent."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.linkedin_send.vocabulary import ALREADY_CONNECTED, APPROVED, CONNECT, NOT_CONNECTED, OPEN, PROFILE_NOT_FOUND
from gtm.modules.outreach import linkedin_touch, message_check, system_tasks
from gtm.modules.prospects import reach
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.outbound import BLOCKED_NOTE, is_test_lead, may_reach

CONNECT_LIMIT = 300
WAITING = "Watchtower only reads LinkedIn. Copy it across, send it on LinkedIn yourself, then press Mark sent."
NOT_SENT_ACTION = "linkedin_not_sent"
_WHY = {
    ALREADY_CONNECTED: "You're already connected, so send it as a message.",
    NOT_CONNECTED: "You aren't connected yet, so send a connection request first.",
    PROFILE_NOT_FOUND: "LinkedIn couldn't find their profile.",
}
_q = LinkedInSendItemRecord


async def send(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, text: str, now: datetime) -> LinkedInSendItemRecord:
    """Everything that would stop a campaign step stops this, and nothing reaches LinkedIn except through the queue's own limits."""
    words = text.strip()
    if not await send_settings.sending_on(session, rep_id):
        raise Unprocessable("Watchtower isn't connected for you, so copy it across and mark it sent.")
    await send_settings.stop_if_out_of_date(session, rep_id)
    contact = await session.get(ProspectRecord, contact_id)
    if contact is None:
        raise NotFound("That prospect doesn't exist.")
    state = (await reach.for_prospect(session, contact_id)).linkedin
    if not state.live:
        raise Unprocessable(state.reason or "Nothing should go to them on LinkedIn.")
    if not (contact.linkedin_url or "").strip():
        raise Unprocessable("They have no LinkedIn profile on file, so Watchtower can't send this.")
    if not may_reach(contact.email) or is_test_lead(contact):
        raise Unprocessable(BLOCKED_NOTE)
    if not words:
        raise Unprocessable("Write the message first.")
    if kind == CONNECT and len(words) > CONNECT_LIMIT:
        raise Unprocessable(f"LinkedIn cuts a connection request at {CONNECT_LIMIT} characters.")
    # The one check on everything that goes out: what can't be read comes back to them, and their words aren't changed.
    if stops := message_check.check(words, kind="linkedin_connect" if kind == CONNECT else "linkedin_message").stops:
        raise Unprocessable(stops[0])
    if await session.scalar(select(_q.id).where(_q.contact_id == contact_id, _q.rep_user_id == rep_id, _q.status.in_(OPEN)).limit(1)):
        raise Unprocessable("Watchtower already has a message waiting for them. Sending this too would reach them twice.")
    item = _q(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=contact_id, draft_id=None, campaign_step_id=None, kind=kind, text=words, status=APPROVED, approved_at=now, approved_by=rep_id, attempts=0, created_at=now, updated_at=now)
    session.add(item)
    await session.flush()
    return item


async def record_sent(session: AsyncSession, item: LinkedInSendItemRecord, rep_id: uuid.UUID, at: datetime) -> None:
    """On their timeline like any touch, and where this rep stands with them moves on."""
    channel = "linkedin_connect" if item.kind == CONNECT else "linkedin_message"
    await linkedin_touch.log(session, item.contact_id, rep_id, item.text, {"event": channel, "via": "watchtower", "typed": True}, at)
    contact = await session.get(ProspectRecord, item.contact_id)
    if contact is not None:
        contact.linkedin_last_at = at
        if item.kind == CONNECT and (contact.linkedin_status or "none") == "none":
            contact.linkedin_status = "sent"
    await linkedin_touch.set_link(session, item.contact_id, rep_id, "pending" if item.kind == CONNECT else "messaged", at)


async def did_not_go(session: AsyncSession, item: LinkedInSendItemRecord, status: str, now: datetime) -> None:
    """Nobody's watching a card for this one, so the rep gets a task with their own words in it."""
    contact = await session.get(ProspectRecord, item.contact_id)
    why = _WHY.get(status, "It didn't go.")
    await system_tasks.add(
        session, action=NOT_SENT_ACTION, title=f"LinkedIn message to {contact.name if contact else 'them'} didn't go", description=f"{why}\n\nYou wrote: {item.text}", entity_type="contact", entity_id=item.contact_id,
        assigned_to=item.rep_user_id, payload={}, system_key=f"linkedin_typed:{item.id}", now=now,
    )  # fmt: skip
