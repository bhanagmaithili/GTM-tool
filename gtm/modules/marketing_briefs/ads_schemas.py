"""Paid media as the API shows it. Names start with MarketingAd: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class MarketingAdSwitches(BaseModel):
    create_draft: bool = Field(False, description="Whether 'Create as draft' may be pressed on a campaign. Off until Rakesh says.")
    budget_write: bool = Field(False, description="Whether an approved budget move may be written to the platform (after a person confirms). Off until Rakesh says.")
    p5_campaign_cap: int = Field(5, description="The most P5 (persona ads) campaigns that may be active or paused at once. An admin sets it; 5 until Rakesh says.")


class MarketingAdSwitchesChange(BaseModel):
    create_draft: bool | None = None
    budget_write: bool | None = None
    p5_campaign_cap: int | None = Field(None, ge=1, le=100)


class MarketingCampaignPiece(BaseModel):
    piece_id: uuid.UUID
    title: str
    status: str = Field(description="The piece's own status: draft, in_review, sent_back, approved or posted.")
    owner: PersonRef | None = Field(None, description="Who it is waiting on now.")
    chain_step: int = 0


class MarketingCampaignPieceList(BaseModel):
    items: list[MarketingCampaignPiece]
    all_approved: bool = Field(description="True when there is at least one piece and every one is approved or posted: the condition for 'Create as draft'.")


class MarketingCampaignPieceLink(BaseModel):
    piece_id: uuid.UUID


class MarketingAdAction(BaseModel):
    id: uuid.UUID
    kind: Literal["create_draft", "budget_cap"]
    campaign_id: uuid.UUID
    budget_move_id: uuid.UUID | None
    new_cap: Decimal | None
    state: Literal["requested", "done", "failed", "cancelled"]
    requested_by: PersonRef | None
    confirmed_by: PersonRef | None
    confirmed_at: UtcDatetime | None
    note: str | None
    created_at: UtcDatetime


class MarketingAdActionList(BaseModel):
    items: list[MarketingAdAction]


class MarketingAdStatus(BaseModel):
    campaign_id: uuid.UUID
    ad_status: str | None
    ad_status_at: UtcDatetime | None
