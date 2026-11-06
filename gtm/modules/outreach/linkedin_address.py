"""Adding the LinkedIn address of someone whose LinkedIn step has none (Rakesh, 6 Nov 2026): the rep searches the web, finds their profile, pastes it on the card.

It goes where the CRM keeps it, the prospect's linkedin_url, through the same update a rep's edit uses (history, a manual source, the version), so Watchtower's
matching and Open link work from then on. It leaves a small activity on the prospect's timeline. Only whoever sends the step, or an admin, can add it.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import column, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy import String, Text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import actions
from gtm.modules.outreach.schemas import DraftCard
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects import commands
from gtm.modules.prospects.schemas import ProspectPatch
from gtm.modules.prospects.linkedin_address import public_profile
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable

_activities = table("activities", column("id", UUID), column("contact_id", UUID), column("type", String), column("source", String), column("content", Text), column("created_at"), column("created_by_id", UUID))


async def save(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, raw: str | None, now: datetime) -> DraftCard:
    draft, enrollment = await actions._draft(session, actor, draft_id)
    if draft.channel not in LINKEDIN_CHANNELS:
        raise Unprocessable("Only a LinkedIn step needs a LinkedIn address.")
    if not (actor.is_admin or actor.user_id == enrollment.sender_id):
        raise Forbidden("Only whoever sends this step, or an admin, can add their LinkedIn address.")
    address = public_profile(raw)
    contact = await session.get(ProspectRecord, draft.contact_id)
    if contact is None:
        raise Unprocessable("That prospect isn't there any more.")
    await session.refresh(contact)  # the version a trigger moved, not the one this session last read
    if contact.linkedin_url != address:
        await commands.update_prospect(session, actor, contact.id, ProspectPatch(version=contact.version, linkedin_url=address))
        await session.execute(_activities.insert().values(id=uuid.uuid4(), contact_id=contact.id, type="field_change", source="system", content=f"LinkedIn address added by {actor.name}: {address}", created_at=now, created_by_id=actor.user_id))
        await session.commit()
    return await actions._card(session, draft)
