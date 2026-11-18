"""GET /events/{event_id}/invites: the invite funnel for an event. Read only; the people who run event account lists (marketing, admin) can read it."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.events import accounts_service as service
from gtm.modules.events import invite_funnel
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/{event_id}")


@router.get("/invites", response_model=invite_funnel.InviteFunnel)
async def event_invites(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> invite_funnel.InviteFunnel:
    """Invited, replied, registered, attended for this event, plus who got a personal-invite task. A stage nothing reads yet has a null count."""
    if not actor.can("manage_event_accounts"):
        raise Forbidden("Reading an event's invites isn't part of your role.")
    await service.event_of(session, event_id)
    return await invite_funnel.read(session, event_id)
