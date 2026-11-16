"""Tracked links for marketing assets: /marketing/assets/{id}/tracked-link and the bulk /marketing/assets/tracked-links."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.marketing_assets import service
from gtm.modules.marketing_assets.links import KEYS, tracked_link
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter()


class MarketingAssetLink(BaseModel):
    asset_id: uuid.UUID
    asset_key: str
    title: str
    kind: str
    link: str | None = Field(description="The address with its tracking; null while the asset has no http(s) address.")
    reason: str | None = Field(None, description="Why there is no link.")
    utm_source: str
    utm_medium: str
    utm_campaign: str
    utm_content: str


class MarketingAssetLinks(BaseModel):
    items: list[MarketingAssetLink]


def _fill(row: AssetRecord) -> MarketingAssetLink:
    """The asset's link; the values it uses are saved on the asset when it had none, so a lead that comes through the link matches it."""
    link, values = tracked_link(row)
    for key in KEYS:
        if not getattr(row, key):
            setattr(row, key, values[key])
    return MarketingAssetLink(
        asset_id=row.id, asset_key=row.asset_key, title=row.title, kind=row.kind, link=link, reason=None if link else "Add the asset's address first.", **values
    )  # fmt: skip


@router.get("/tracked-links", response_model=MarketingAssetLinks)
async def list_tracked_links(session: DbSession, actor: CurrentActor, kind: Annotated[str | None, Query(description="Only this kind.")] = None) -> MarketingAssetLinks:
    """Every asset's tracked link, for the newsletters, community cards and share kits that go out in bulk."""
    service.require_marketing(actor)
    query = select(AssetRecord).order_by(AssetRecord.created_at.desc())
    if kind:
        query = query.where(AssetRecord.kind == kind)
    items = [_fill(row) for row in (await session.scalars(query)).all()]
    await session.commit()
    return MarketingAssetLinks(items=items)


@router.post("/{asset_id}/tracked-link", response_model=MarketingAssetLink)
async def make_tracked_link(asset_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAssetLink:
    """One asset's tracked link. Asking again gives the same link."""
    service.require_marketing(actor)
    item = _fill(await service.get(session, asset_id))
    await session.commit()
    return item
