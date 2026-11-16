"""Gap list schemas. Names start with MarketingGap / MarketingSearch (schema names are global in the OpenAPI document)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class MarketingSearchUpload(BaseModel):
    id: uuid.UUID | None = Field(None, description="Null for a preview: nothing was stored.")
    kind: Literal["query", "page"]
    file_name: str
    as_of: date
    rows_total: int
    rows_stored: int
    gaps: int = Field(description="How many rows of this file are gaps under the rule.")
    bad: list[dict[str, object]]
    preview: bool = False
    created_at: UtcDatetime | None = None


class MarketingGapRow(BaseModel):
    kind: Literal["query", "page"]
    text: str
    impressions: int
    clicks: int
    ctr: float
    position: float
    reason: Literal["position_8_30", "low_ctr_top_10"]
    channel: Literal["SEO", "AEO"]
    owner: str
    brief_id: uuid.UUID | None = Field(None, description="The brief already made from this row.")


class MarketingGapList(BaseModel):
    items: list[MarketingGapRow]
    as_of: date | None = Field(None, description="Newest export used.")
    stale_days: int | None = Field(None, description="Days since as_of; over 35 means the numbers no longer cover the last 28 days.")
    has_queries: bool
    has_pages: bool


class MarketingGapBriefWrite(BaseModel):
    kind: Literal["query", "page"]
    text: str = Field(min_length=1, max_length=2000)
