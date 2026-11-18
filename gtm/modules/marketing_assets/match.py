"""Which marketing asset a lead came through (M2 phase 2). Never raises and never blocks a lead: no match, or any failure, leaves the lead as it was."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.links import AUTHOR_SEP, slug
from gtm.modules.marketing_assets.metrics_parse import normalise_url
from gtm.modules.marketing_assets.models import AssetRecord


async def asset_id_for(session: AsyncSession, tracked: dict[str, str]) -> str | None:
    """The asset whose key is the lead's asset (or utm_content, a share kit's author suffix aside), else the one asset whose utm_campaign the lead carries, else the one asset whose page is the lead's landing page."""
    try:
        async with session.begin_nested():
            keys = [key for key in (slug(tracked.get("asset")), slug((tracked.get("utm_content") or "").split(AUTHOR_SEP)[0])) if key]
            for key in keys:
                found = await session.scalar(select(AssetRecord.id).where(AssetRecord.asset_key == key))
                if found:
                    return str(found)
            campaign = (tracked.get("utm_campaign") or "").strip().lower()
            if campaign:
                ids = (await session.scalars(select(AssetRecord.id).where(func.lower(AssetRecord.utm_campaign) == campaign).limit(2))).all()
                if len(ids) == 1:  # a campaign shared by several assets names none of them
                    return str(ids[0])
            page = normalise_url(tracked.get("landing_page_url"))  # last: the page the form was on, matched the way the Google sync matches pages (host + path)
            if page:
                rows = (await session.execute(select(AssetRecord.id, AssetRecord.url).where(AssetRecord.url.is_not(None)))).all()
                hits = [str(i) for i, url in rows if normalise_url(url) == page]
                if len(hits) == 1:  # two assets on one page name neither
                    return hits[0]
    except Exception:
        return None
    return None


async def with_asset(session: AsyncSession, tracked: dict[str, Any]) -> dict[str, Any]:
    """tracked with asset_id added when an asset matches."""
    if not tracked:
        return tracked
    found = await asset_id_for(session, tracked)
    return {**tracked, "asset_id": found} if found else tracked
