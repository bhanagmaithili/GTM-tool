from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Step = Literal["added", "assigned", "touched", "demo_scheduled", "demo_done", "closed_won"]
Pickup = Literal["unassigned", "waiting", "overdue", "picked_up"]


class FunnelStep(BaseModel):
    key: Step
    label: str
    count: int
    pct_of_previous: float | None
    pct_of_added: float | None


class StageTile(BaseModel):
    key: str
    label: str
    count: int


class ChannelRow(BaseModel):
    value: str = Field(description='As stored: a source key, "events:<name>", "other:<text>", or "" when unspecified.')
    label: str
    added: int
    assigned: int
    touched: int
    demo_scheduled: int
    demo_done: int
    closed_won: int
    to_demo_pct: float | None


AttributionBy = Literal["source", "medium", "campaign", "content"]


class AttributionRow(BaseModel):
    value: str = Field(description='The UTM value, lower-cased and trimmed; "" is the "Not tracked" row (leads that came in without it).')
    label: str
    leads: int
    assigned: int
    first_touch: int
    demos: int = Field(description="Demo scheduled or later.")
    converted: int = Field(description="Won.")


class MarketingAttribution(BaseModel):
    days: int
    by: AttributionBy
    rows: list[AttributionRow]


class PickupCounts(BaseModel):
    unassigned: int
    waiting: int = Field(description="Assigned within the pickup window; nobody has touched them yet.")
    overdue: int = Field(description="Assigned longer ago than the pickup window and still untouched.")


class MarketingSummary(BaseModel):
    days: int
    funnel: list[FunnelStep]
    prospects_added: int
    hours_to_first_touch: float | None = Field(description="Median hours from being added to the first call, email, LinkedIn touch or meeting.")
    pickup: PickupCounts
    pickup_window_hours: int
    pipeline: list[StageTile] = Field(description="Marketing deals reaching each stage for the first time in the range.")
    won_value: float
    channels: list[ChannelRow]


class MarketingAccount(BaseModel):
    id: uuid.UUID
    name: str
    channel: str
    channel_label: str
    added_at: UtcDatetime
    sdr: PersonRef | None
    owner: PersonRef | None
    assigned_at: UtcDatetime | None
    first_touch_at: UtcDatetime | None
    pickup: Pickup
    nudged: bool = Field(description="The 24-hour no-activity reminder went out for it.")
    demo_scheduled: bool
    demo_done: bool
    won: bool
    shared: bool = Field(description="A regular account in Accounts too; sdr and owner are its marketing AE and SDR.")
    deal: "LiveDeal | None" = Field(None, description="Where the account sits in the pipeline now: its most recently moved live deal.")


class LiveDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    stage_label: str
    stage_group: str = Field(description="active or closed.")


class DealAccount(BaseModel):
    id: uuid.UUID
    name: str


class MarketingDeal(BaseModel):
    id: uuid.UUID
    name: str
    account: DealAccount | None
    owner: PersonRef | None
    sdr: PersonRef | None
    reached_at: UtcDatetime
    meeting_date: date | None
    meeting_with: str | None
    value: float | None
    currency: str
    events: list[str]
