"""Paid media: pieces on a campaign, the draft step, budget writes and status read-back. /marketing/campaigns/{id}/... and /marketing/ad-actions."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs import ads_push, campaign_pieces
from gtm.modules.marketing_briefs.ads_schemas import (
    MarketingAdAction, MarketingAdActionList, MarketingAdStatus, MarketingAdSwitches, MarketingAdSwitchesChange, MarketingCampaignPieceLink, MarketingCampaignPieceList,
)
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing", tags=["marketing-ads"])


@router.get("/ad-switches", response_model=MarketingAdSwitches)
async def get_marketing_ad_switches(session: DbSession, actor: CurrentActor) -> MarketingAdSwitches:
    """Whether the two ad platform steps are on. Both are off until Rakesh says. For the marketing team and admins, like every other ad step."""
    require_marketing(actor)
    return await ads_push.switches(session)


@router.put("/ad-switches", response_model=MarketingAdSwitches)
async def set_marketing_ad_switches(body: MarketingAdSwitchesChange, session: DbSession, actor: CurrentActor) -> MarketingAdSwitches:
    return await ads_push.save_switches(session, actor, body)


@router.get("/campaigns/{campaign_id}/ad-copy", response_model=MarketingCampaignPieceList)
async def list_marketing_campaign_ad_copy(campaign_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingCampaignPieceList:
    return await campaign_pieces.listing(session, actor, campaign_id)


@router.post("/campaigns/{campaign_id}/ad-copy", response_model=MarketingCampaignPieceList, status_code=201)
async def link_marketing_campaign_ad_copy(campaign_id: uuid.UUID, body: MarketingCampaignPieceLink, session: DbSession, actor: CurrentActor) -> MarketingCampaignPieceList:
    """Link an Ad copy piece to the campaign. Only a piece of kind Ad copy can be linked."""
    return await campaign_pieces.link(session, actor, campaign_id, body.piece_id)


@router.delete("/campaigns/{campaign_id}/ad-copy/{piece_id}", response_model=MarketingCampaignPieceList)
async def unlink_marketing_campaign_ad_copy(campaign_id: uuid.UUID, piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingCampaignPieceList:
    return await campaign_pieces.unlink(session, actor, campaign_id, piece_id)


@router.get("/campaigns/{campaign_id}/ad-actions", response_model=MarketingAdActionList)
async def list_marketing_campaign_ad_actions(campaign_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAdActionList:
    """Every step taken toward the ad platform for this campaign, newest first."""
    return await ads_push.actions(session, actor, campaign_id)


@router.post("/campaigns/{campaign_id}/ad-draft", response_model=MarketingAdAction, status_code=201)
async def create_marketing_campaign_ad_draft(campaign_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAdAction:
    """Create the approved campaign on its ad platform as a DRAFT. Refused (409) while the step is off, and until every linked Ad copy piece is approved. A person makes it live there."""
    return await ads_push.create_draft(session, actor, campaign_id)


@router.post("/campaigns/{campaign_id}/ad-status/refresh", response_model=MarketingAdStatus)
async def refresh_marketing_campaign_ad_status(campaign_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAdStatus:
    """Read the campaign's status (draft, paused or active) back from the platform."""
    return await ads_push.refresh_status(session, actor, campaign_id)


@router.post("/budget-moves/{move_id}/ad-cap", response_model=MarketingAdActionList, status_code=201)
async def request_marketing_budget_move_ad_cap(move_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAdActionList:
    """Ask to write an approved budget move's new caps to the platform. Each waits for a person's confirmation; nothing is written yet. Refused (409) while the step is off."""
    return await ads_push.request_budget_cap(session, actor, move_id)


@router.post("/ad-actions/{action_id}/confirm", response_model=MarketingAdAction)
async def confirm_marketing_ad_action(action_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAdAction:
    """A person confirms a waiting budget write; only now does it reach the platform. Someone else than the person who asked, unless an admin."""
    return await ads_push.confirm(session, actor, action_id)


@router.post("/ad-actions/{action_id}/cancel", response_model=MarketingAdAction)
async def cancel_marketing_ad_action(action_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingAdAction:
    return await ads_push.cancel(session, actor, action_id)
