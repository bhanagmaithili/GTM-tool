"""Marketing assets as the API shows them. Names start with MarketingAsset: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.platform.picklists import PicklistOption
from gtm.platform.types import UtcDatetime


class MarketingAssetWrite(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    kind: str = Field(max_length=40, description="One of the kinds in Settings (page, post, article, newsletter, community_card, share_kit, ad, video, other by default).")
    asset_key: str | None = Field(None, max_length=120, description="The slug leads carry as their asset. Made from the title when left out.")
    channel: str | None = Field(None, max_length=120)
    program: str | None = Field(None, max_length=200)
    campaign: str | None = Field(None, max_length=200)
    campaign_id: uuid.UUID | None = Field(None, description="A campaign record this asset belongs to; its key becomes the asset's campaign when none is set.")
    url: str | None = Field(None, max_length=2000, description="The posted or live address. Unique when set.")
    owner_id: uuid.UUID | None = None
    author_id: uuid.UUID | None = None
    author_name: str | None = Field(None, max_length=200)
    utm_source: str | None = Field(None, max_length=200)
    utm_medium: str | None = Field(None, max_length=200)
    utm_campaign: str | None = Field(None, max_length=200)
    utm_content: str | None = Field(None, max_length=200)
    status: str | None = Field(None, max_length=40)
    posted_at: UtcDatetime | None = None


class MarketingAssetUpdate(BaseModel):
    """Only the fields sent change; an empty text clears an optional one."""

    title: str | None = Field(None, min_length=1, max_length=300)
    kind: str | None = Field(None, max_length=40)
    asset_key: str | None = Field(None, max_length=120)
    channel: str | None = Field(None, max_length=120)
    program: str | None = Field(None, max_length=200)
    campaign: str | None = Field(None, max_length=200)
    campaign_id: uuid.UUID | None = None
    url: str | None = Field(None, max_length=2000)
    owner_id: uuid.UUID | None = None
    author_id: uuid.UUID | None = None
    author_name: str | None = Field(None, max_length=200)
    utm_source: str | None = Field(None, max_length=200)
    utm_medium: str | None = Field(None, max_length=200)
    utm_campaign: str | None = Field(None, max_length=200)
    utm_content: str | None = Field(None, max_length=200)
    status: str | None = Field(None, max_length=40)
    posted_at: UtcDatetime | None = None


class MarketingAsset(BaseModel):
    id: uuid.UUID
    asset_key: str
    title: str
    kind: str
    channel: str | None
    program: str | None
    campaign: str | None
    campaign_id: uuid.UUID | None = None
    url: str | None
    owner_id: uuid.UUID | None
    author_id: uuid.UUID | None
    author_name: str | None
    utm_source: str | None
    utm_medium: str | None
    utm_campaign: str | None
    utm_content: str | None
    status: str
    posted_at: UtcDatetime | None
    created_by_id: uuid.UUID | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class MarketingAssetList(BaseModel):
    items: list[MarketingAsset]
    kinds: list[PicklistOption] = Field(description="The kinds Settings offers, for the add form.")
