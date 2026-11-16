"""Which campaign a lead came from, matched on utm_campaign (B17-2, 17 Nov 2026). Never raises and never blocks a lead.

The campaign's key is the utm_campaign its tracked link carries. A lead whose utm_campaign equals it (case-insensitive) gets the campaign's name as its
``campaign`` and the campaign's id as ``campaign_id``, unless the sender already named a campaign. No match, or any failure, leaves the lead as it was."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_briefs.campaign_models import CampaignRecord


async def with_campaign(session: AsyncSession, tracked: dict[str, Any]) -> dict[str, Any]:
    key = (tracked.get("utm_campaign") or "").strip().lower()
    if not key or tracked.get("campaign"):
        return tracked
    try:
        async with session.begin_nested():
            row = (await session.execute(select(CampaignRecord.id, CampaignRecord.name).where(func.lower(CampaignRecord.campaign_key) == key).limit(1))).first()
    except Exception:
        return tracked
    return {**tracked, "campaign": row.name, "campaign_id": str(row.id)} if row else tracked
