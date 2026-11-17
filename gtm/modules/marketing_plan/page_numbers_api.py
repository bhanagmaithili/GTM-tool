"""GET /marketing/control/channels/{channel_id}/pages: a channel's pages with their latest synced Search Console week. Marketing admins only; read only."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.marketing_plan import page_numbers
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.db import DbSession

router = APIRouter()


@router.get("/channels/{channel_id}/pages", response_model=page_numbers.PlanPageNumbers)
async def control_channel_pages(
    channel_id: uuid.UUID, session: DbSession, actor: MarketingAdmin
) -> page_numbers.PlanPageNumbers:
    """The pages registered under this channel (matched by channel name, a trailing '(n)' ignored) with non-brand clicks, impressions, clicks and position for the latest synced week, as of that week's Sunday."""
    return await page_numbers.for_channel_id(session, channel_id)
