"""The page list the website sanity check (marketing.audit.website_sanity) is asked to look at.

The CRM sends the pages it knows: every asset that has a live address. Studio adds the pages in the sitemap (the CRM has no sitemap). ``expected`` carries only what the asset
itself holds; anything the CRM does not hold yet is left out and the agent checks what it can.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.identity import UserRecord

CAP = 500


async def pages(session: AsyncSession) -> list[dict[str, Any]]:
    assets = list(await session.scalars(select(AssetRecord).where(AssetRecord.url.is_not(None), AssetRecord.status == "posted").order_by(AssetRecord.posted_at.desc().nullslast()).limit(CAP)))
    ids = {a.owner_id for a in assets if a.owner_id}
    names = {u.id: u.name for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))} if ids else {}
    return [{"url": a.url, "page_type": a.kind, "channel": a.channel, "owner": names.get(a.owner_id) if a.owner_id else None, "expected": {}} for a in assets]
