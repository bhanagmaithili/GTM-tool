"""Marketing assets: /marketing/assets. Marketing roles and admins; the check lives in the service, so a new route can't skip it."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.marketing_assets import links_api, metrics_api, service
from gtm.modules.marketing_assets.schemas import MarketingAsset, MarketingAssetList, MarketingAssetUpdate, MarketingAssetWrite
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/assets", tags=["marketing-assets"])
router.include_router(links_api.router)  # phase 2: tracked links; first, so /tracked-links is not read as an id
router.include_router(metrics_api.router)  # phase 3: metrics; before the /{asset_id} routes below


@router.post("", response_model=MarketingAsset, status_code=201)
async def create_marketing_asset(body: MarketingAssetWrite, session: DbSession, actor: CurrentActor) -> MarketingAsset:
    """Add an asset. Its key (the slug leads carry as their asset) is made from the title when not given."""
    return await service.create(session, actor, body)


@router.get("", response_model=MarketingAssetList)
async def list_marketing_assets(session: DbSession, actor: CurrentActor, kind: Annotated[str | None, Query(description="Only this kind.")] = None) -> MarketingAssetList:
    return await service.listing(session, actor, kind)


@router.get("/{asset_id}", response_model=MarketingAsset)
async def get_marketing_asset(asset_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAsset:
    return await service.detail(session, actor, asset_id)


@router.patch("/{asset_id}", response_model=MarketingAsset)
async def update_marketing_asset(asset_id: uuid.UUID, body: MarketingAssetUpdate, session: DbSession, actor: CurrentActor) -> MarketingAsset:
    return await service.update(session, actor, asset_id, body)
