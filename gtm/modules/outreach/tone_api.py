"""Settings → Outreach → Reply tone read."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.outreach import tone_settings
from gtm.modules.outreach.tone_settings import ToneBackfillPreview, ToneStatus, ToneSwitch
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach/reply-tone", tags=["outreach"])


@router.get("", response_model=ToneStatus)
async def get_reply_tone_read(session: DbSession, actor: CurrentActor) -> ToneStatus:
    """The switch, and what the read did lately."""
    return await tone_settings.status(session, actor, utc_now_naive())


@router.put("", response_model=ToneStatus)
async def switch_reply_tone_read(body: ToneSwitch, session: DbSession, actor: CurrentActor) -> ToneStatus:
    """Switch the read on or off (admins)."""
    return await tone_settings.switch(session, actor, body.on, utc_now_naive())


@router.post("/backfill-preview", response_model=ToneBackfillPreview)
async def preview_reply_tone_backfill(session: DbSession, actor: CurrentActor) -> ToneBackfillPreview:
    """A dry run of reading the last 60 days: the count, the cost, a sample of real reads. Nothing is stored."""
    return await tone_settings.preview(session, actor, utc_now_naive())


@router.post("/backfill", response_model=ToneStatus)
async def run_reply_tone_backfill(session: DbSession, actor: CurrentActor) -> ToneStatus:
    """Queue the last 60 days to be read (admins). Needs the switch on to start."""
    return await tone_settings.run_backfill(session, actor, utc_now_naive())
