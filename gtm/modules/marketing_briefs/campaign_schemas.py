"""Campaigns as the API shows them. Names start with MarketingCampaign: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

CampaignStatus = Literal["planned", "active", "paused", "done"]
AdPlatform = Literal["linkedin", "google", "reddit"]


class MarketingCampaignWrite(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    campaign_key: str | None = Field(None, max_length=120, description="The utm_campaign leads carry. Made from the name when left out.")
    goal: str | None = Field(None, max_length=3000)
    budget_cap: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2, description="The most this campaign may spend, in its currency. Nothing enforces it; it is shown beside spend.")
    currency: str = Field("USD", min_length=3, max_length=3)
    starts_on: date | None = None
    ends_on: date | None = None
    owner_id: uuid.UUID | None = None
    status: CampaignStatus = "planned"
    landing_url: str | None = Field(None, max_length=2000, description="The address the tracked link points at.")
    utm_source: str | None = Field(None, max_length=200)
    utm_medium: str | None = Field(None, max_length=200)
    program: str | None = Field(None, max_length=40, description="The program the campaign belongs to, e.g. P5 (persona ads to the list).")
    audience_source: str | None = Field(None, max_length=120, description="A short tag for where the audience comes from.")
    audience_rule: str | None = Field(None, max_length=2000, description="The rule that picks the audience, in words.")
    audience_size: int | None = Field(None, ge=0, description="How many people or accounts the audience has, as last counted.")
    ad_platform: AdPlatform | None = None
    ad_account_id: str | None = Field(None, max_length=60, description="The ad account the campaign runs in on that platform.")


class MarketingCampaignUpdate(BaseModel):
    """Only the fields sent change; null or empty text clears an optional one."""

    name: str | None = Field(None, min_length=1, max_length=200)
    goal: str | None = Field(None, max_length=3000)
    budget_cap: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2)
    currency: str | None = Field(None, min_length=3, max_length=3)
    starts_on: date | None = None
    ends_on: date | None = None
    owner_id: uuid.UUID | None = None
    status: CampaignStatus | None = None
    landing_url: str | None = Field(None, max_length=2000)
    utm_source: str | None = Field(None, max_length=200)
    utm_medium: str | None = Field(None, max_length=200)
    program: str | None = Field(None, max_length=40, description="The program the campaign belongs to, e.g. P5 (persona ads to the list).")
    audience_source: str | None = Field(None, max_length=120, description="A short tag for where the audience comes from.")
    audience_rule: str | None = Field(None, max_length=2000, description="The rule that picks the audience, in words.")
    audience_size: int | None = Field(None, ge=0, description="How many people or accounts the audience has, as last counted.")
    ad_platform: AdPlatform | None = None
    ad_account_id: str | None = Field(None, max_length=60, description="The ad account the campaign runs in on that platform.")


class MarketingCampaign(BaseModel):
    id: uuid.UUID
    name: str
    campaign_key: str
    goal: str | None
    budget_cap: Decimal | None
    currency: str
    starts_on: date | None
    ends_on: date | None
    owner_id: uuid.UUID | None
    status: str
    landing_url: str | None
    utm_source: str | None
    utm_medium: str | None
    program: str | None = None
    audience_source: str | None = None
    audience_rule: str | None = None
    audience_size: int | None = None
    ad_platform: str | None = None
    ad_account_id: str | None = None
    ad_external_id: str | None = Field(None, description="The platform's own id for the campaign, once a draft exists there.")
    ad_status: str | None = Field(None, description="draft, paused or active, as last read back from the platform; empty until it has been.")
    ad_status_at: UtcDatetime | None = None
    ad_copy: int = Field(0, description="Ad copy pieces linked to this campaign.")
    ad_copy_approved: int = Field(0, description="How many of them are approved or posted.")
    briefs: int = Field(0, description="Briefs in this campaign.")
    assets: int = Field(0, description="Assets in this campaign.")
    created_at: UtcDatetime


class MarketingCampaignList(BaseModel):
    items: list[MarketingCampaign]


class MarketingCampaignLink(BaseModel):
    campaign_id: uuid.UUID
    link: str | None = Field(description="The landing address with utm_source, utm_medium and utm_campaign; null while the campaign has no landing address.")
    reason: str | None = None
    utm_source: str
    utm_medium: str
    utm_campaign: str
