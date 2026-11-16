from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Platform = Literal["linkedin", "reddit"]


class AdExportSummary(BaseModel):
    id: uuid.UUID
    platform: Platform
    period_from: date | None
    period_to: date | None
    file_name: str
    status: str
    totals: dict[str, Any] = Field(description="by_currency {spend, impressions, clicks, conversions} (never summed across currencies), rows, bad_rows, errors.")
    uploaded_by: uuid.UUID | None
    created_at: datetime
    has_review: bool


class AdExport(AdExportSummary):
    rows: list[dict[str, Any]]
    review: dict[str, Any] | None
    studio_run_id: uuid.UUID | None


class AdExportUploaded(BaseModel):
    export: AdExport
    review_started: bool
    message: str = Field(description='"Review started" or "Stored, review not started" with the reason.')


class AdExportResult(BaseModel):
    status: Literal["succeeded", "failed"] = "succeeded"
    review: dict[str, Any] | None = None
    error: str | None = None


class AdsReviewSwitch(BaseModel):
    on: bool = Field(description="Whether an upload starts the Studio ads review run. Off by default.")
    slot_ready: bool = Field(description="Whether the marketing.ads_review Studio slot is on and has what it needs to start.")


class AdsReviewSwitchChange(BaseModel):
    on: bool
