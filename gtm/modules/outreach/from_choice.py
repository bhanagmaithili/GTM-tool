"""The From on a Review & send card (spec 49.6). Rotation always picks it: the identity this person has already heard from, else the one
with most left today. A rep with more than one identity gets a drop-down, and changes it only to override, for that card and the
later emails to someone with no earlier thread. Someone who's heard from one identity stays on it and its thread.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import actions, page
from gtm.modules.outreach.from_options import OPEN, fixed
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.placing import sticky_inbox
from gtm.modules.outreach.schemas import DraftCard
from gtm.modules.outreach.vocabulary import EMAIL_CHANNELS, INBOX_ACTIVE
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable

_d = OutreachDraftRecord
_i = OutreachInboxRecord
STAYS = "They've already heard from {email}, so their emails stay on it and its thread."
async def choose(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, inbox_id: uuid.UUID, now: datetime) -> DraftCard:
    """The rep's override: this card, and the later emails to this person while they've no thread yet. What's placed is placed again."""
    draft, enrollment = await actions._draft(session, actor, draft_id)
    heard = await sticky_inbox(session, draft.contact_id, enrollment.sender_id)
    if fixed(draft, heard):
        heard_from = await session.get(_i, heard) if heard else None
        raise Unprocessable(STAYS.format(email=heard_from.email) if heard_from else "Its From can't change now.")
    inbox = await session.get(_i, inbox_id)
    if inbox is None or inbox.user_id != enrollment.sender_id or inbox.status != INBOX_ACTIVE:
        raise Unprocessable("That address can't send for this campaign.")
    later = select(_d.id).where(_d.enrollment_id == draft.enrollment_id, _d.channel.in_(EMAIL_CHANNELS), _d.status.in_(OPEN), _d.claimed_at.is_(None), _d.sent_at.is_(None))
    ids = [draft.id, *(await session.scalars(later)).all()]
    await session.execute(update(_d).where(_d.id.in_(ids)).values(chosen_inbox_id=inbox.id, updated_at=now))
    await session.execute(update(_d).where(_d.id.in_(ids), _d.status == "scheduled", _d.claimed_at.is_(None)).values(status="approved", outreach_inbox_id=None, scheduled_for=None, capacity_wait=False, send_note=None))
    await session.commit()
    session.expire_all()
    return await page.card_of(session, draft_id)
