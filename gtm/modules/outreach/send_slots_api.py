"""Suggested times for Send later."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from gtm.modules.outreach import send_slots
from gtm.modules.outreach.send_slots import SendSlots
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach/drafts", tags=["outreach"])


@router.get("/{draft_id}/send-slots", response_model=SendSlots)
async def get_send_slots(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor, tz: str | None = Query(None, max_length=64, description="Your time zone.")) -> SendSlots:
    """A few times inside their working hours, on days your inboxes have room, each shown in their time and yours."""
    return await send_slots.for_draft(session, actor, draft_id, tz, utc_now_naive())
