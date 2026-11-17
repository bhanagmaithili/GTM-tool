"""CP1f: tile configuration, manual entry and metric values as the API shows them. Names start with Plan so they stay unique in the OpenAPI document."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

TileKind = Literal["manual", "metric", "asset_metric", "ads_spend", "crm_record", "tasks", "leads", "content", "events"]
# What each kind reads, in words for the editor; the computed kinds cannot be typed into.
KIND_HELP = {
    "manual": "A number typed in here, with its source and date.",
    "metric": "The latest outside-tool number with this metric key (typed in or pulled in by a Studio run).",
    "asset_metric": "Asset metrics (Search Console sync or uploads, LinkedIn): the sum of one metric over the window, e.g. clicks or impressions. Scope it to one channel's pages with metric@channel:Name (e.g. nonbrand_clicks@channel:Pillar pages): then it is the latest synced week, as of that week's Sunday.",
    "ads_spend": "Ad spend from the ads exports, in the window. One currency only; several currencies show no total.",
    "crm_record": "Counted from CRM records by one named reader (Tier 1 accounts, meetings, pipeline, approved facts, permissions, expansion). Read-only; nothing to type.",
    "tasks": "Counted from Marketing tasks. Not connected yet.",
    "leads": "Counted from leads. Not connected yet.",
    "content": "Counted from Review and send pieces. Not connected yet.",
    "events": "Read from the Events module. Not connected yet.",
}
ENTRY_KINDS = ("manual", "metric")


class PlanTileConfig(BaseModel):
    id: uuid.UUID
    label: str
    source_kind: str
    source_ref: str | None
    target: float | None
    context: str | None
    window_days: int | None
    sort_order: int
    value: float | None
    value_source: str | None
    value_as_of: UtcDatetime | None
    can_enter: bool = Field(description="True for manual and metric tiles: a number can be typed in.")
    help: str


class PlanEventChoice(BaseModel):
    id: uuid.UUID
    name: str
    starts: date | None


class PlanSourceChoice(BaseModel):
    id: uuid.UUID
    name: str
    rule: str | None


class PlanTileConfigList(BaseModel):
    items: list[PlanTileConfig]
    kinds: dict[str, str] = Field(description="Every source kind and what it reads.")
    crm_readers: dict[str, str] = Field(default_factory=dict, description="The readers a CRM record tile can use: key and what it counts.")
    event_readers: list[str] = Field(default_factory=list, description="The readers that are about one event: the tile's source detail is reader:<event id>.")
    events: list[PlanEventChoice] = Field(default_factory=list, description="The events a tile can point at.")
    source_readers: list[str] = Field(default_factory=list, description="The readers that are about one lead source: the tile's source detail is reader:<lead source id>.")
    lead_sources: list[PlanSourceChoice] = Field(default_factory=list, description="The lead sources a tile can point at, with their Counted by rule.")


class PlanTileBody(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    source_kind: TileKind = "manual"
    source_ref: str | None = Field(None, max_length=200, description="metric: the metric key. asset_metric: the metric name. ads_spend: linkedin, reddit or empty for all.")
    target: Decimal | None = Field(None, ge=0)
    context: str | None = Field(None, max_length=200)
    window_days: int | None = Field(None, ge=1, le=366)


class PlanTileChange(BaseModel):
    """Only the fields sent change; null clears an optional one."""

    label: str | None = Field(None, min_length=1, max_length=200)
    source_kind: TileKind | None = None
    source_ref: str | None = Field(None, max_length=200)
    target: Decimal | None = Field(None, ge=0)
    context: str | None = Field(None, max_length=200)
    window_days: int | None = Field(None, ge=1, le=366)
    sort_order: int | None = Field(None, ge=0)


class PlanValueBody(BaseModel):
    value: Decimal = Field(max_digits=18, decimal_places=4)
    source: str = Field(min_length=1, max_length=200, description="Where the number came from, e.g. 'GA4, key events report'. Required.")
    as_of: datetime = Field(description="The day or moment the number is true for. Not in the future.")
    unit: str | None = Field(None, max_length=20)
    note: str | None = Field(None, max_length=2000)


class PlanMetricBody(PlanValueBody):
    metric_key: str = Field(min_length=1, max_length=80)
    motion_key: str | None = Field(None, description="The motion it belongs to, if any.")
    channel_id: uuid.UUID | None = None


class PlanMetricValue(BaseModel):
    id: uuid.UUID
    metric_key: str
    value: float
    unit: str | None
    as_of: UtcDatetime
    source: str
    note: str | None
    entered_by: str | None = Field(description="Who typed it; null when a run or the System wrote it.")
    created_at: UtcDatetime


class PlanMetricList(BaseModel):
    items: list[PlanMetricValue]
