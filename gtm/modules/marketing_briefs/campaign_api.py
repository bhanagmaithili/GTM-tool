"""Marketing campaigns: /marketing/campaigns."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.marketing_briefs import campaign_service as service
from gtm.modules.marketing_briefs.campaign_schemas import MarketingCampaign, MarketingCampaignLink, MarketingCampaignList, MarketingCampaignUpdate, MarketingCampaignWrite
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/campaigns", tags=["marketing-campaigns"])


@router.post("", response_model=MarketingCampaign, status_code=201)
async def create_marketing_campaign(body: MarketingCampaignWrite, session: DbSession, actor: CurrentActor) -> MarketingCampaign:
    """Add a campaign: its goal, a budget cap, dates and the landing address its tracked link points at. Nothing is spent or sent."""
    return await service.create(session, actor, body)


@router.get("", response_model=MarketingCampaignList)
async def list_marketing_campaigns(session: DbSession, actor: CurrentActor) -> MarketingCampaignList:
    return await service.listing(session, actor)


@router.get("/{campaign_id}", response_model=MarketingCampaign)
async def get_marketing_campaign(campaign_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingCampaign:
    return await service.detail(session, actor, campaign_id)


@router.patch("/{campaign_id}", response_model=MarketingCampaign)
async def update_marketing_campaign(campaign_id: uuid.UUID, body: MarketingCampaignUpdate, session: DbSession, actor: CurrentActor) -> MarketingCampaign:
    return await service.update(session, actor, campaign_id, body)


@router.post("/{campaign_id}/tracked-link", response_model=MarketingCampaignLink)
async def make_marketing_campaign_link(campaign_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingCampaignLink:
    """The campaign's tracked link (landing address plus utm_source, utm_medium and utm_campaign). Asking again gives the same link."""
    return await service.tracked_link(session, actor, campaign_id)
