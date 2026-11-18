"""live_page: the posted pages to check, ``pages`` [{asset_id, url, title, posted_at}]. When a piece was just posted, only its page; else the 50 most recent posted pages."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.models import AssetRecord

CAP = 50


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    query = select(AssetRecord).where(AssetRecord.url.is_not(None), AssetRecord.status == "posted").order_by(AssetRecord.posted_at.desc().nullslast()).limit(CAP)
    if subject and subject.get("asset_id"):
        try:
            query = query.where(AssetRecord.id == uuid.UUID(str(subject["asset_id"])))
        except ValueError:
            pass
    assets = [a for a in await session.scalars(query)]
    pages = [{"asset_id": str(a.id), "url": a.url, "title": a.title, "posted_at": a.posted_at.isoformat() if a.posted_at else None} for a in assets]
    return ({"pages": pages}, None) if pages else ({}, "No data yet: no posted page to check.")
