from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.engagement.schemas import EngagementBrief, EngagementCount
from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Forecast = Literal["commit", "best_case", "pipeline"]
Flag = Literal["green", "yellow", "red"]


class AccountLink(BaseModel):
    id: uuid.UUID
    name: str


class LatestStageNote(BaseModel):
    to_stage: str
    reason_category: str
    note: str | None
    author: str | None
    created_at: UtcDatetime
    transcribing: bool = False


class DealCard(BaseModel):
    id: uuid.UUID
    name: str
    name_mismatch: bool = Field(False, description="The name shows no trace of the account, and nobody has said that's right.")
    stage: str
    account: AccountLink | None
    value: float | None
    currency: str
    owner: PersonRef | None = Field(description="The AE.")
    sdr: PersonRef | None
    priority: str | None = Field(description="P0, P1 or P2.")
    health: str | None
    health_score: int | None
    close_date_est: date | None = Field(description="The date of meeting: drives analytics and the close-date filters.")
    close_date: date | None = Field(description="The real close date, set by hand.")
    days_in_stage: int
    stalled: bool = Field(description="Longer in this stage than the workspace's threshold, in business days.")
    stall_threshold_days: int | None
    next_step: str | None
    next_step_updated_at: UtcDatetime | None
    next_step_due_at: UtcDatetime | None
    tags: list[str]
    contact_count: int
    last_activity_at: UtcDatetime | None
    engagement: EngagementBrief | None = Field(description="How the deal is being worked by us and answered by them.")
    commit: bool
    meddpicc_score: int | None
    forecast_category: Forecast
    meddpicc_pending: list[str] = Field(default_factory=list, description="What the deal's stage asks of MEDDPICC that it doesn't have yet, in words. Empty when it's caught up, or its stage isn't reminded about.")
    waiting_on_head_of_sales: bool = Field(False, description="Its AE has asked the Head of Sales to let a move through.")
    source: str | None
    geography: str | None
    region: str = Field(description="India, America or Rest of the World; empty when unset.")
    is_marketing_lead: bool
    marketing_source: str | None
    use_case: list[str]
    high_intent: bool = Field(False, description="Intent tracking raised an alert nobody has dealt with yet.")
    high_intent_title: str | None = None
    high_intent_kind: str | None = Field(None, description="buying_signal, deal_acceleration, deal_risk or champion_moved.")
    blinking: bool = Field(False, description="Something new happened: an open alert, not snoozed and not raised in silent mode.")
    intent_score: int | None = None
    intent_trend: str | None = None
    do_not_target: bool = False
    keep_watching: Literal["yes", "no", "until"] = Field("yes", description="Whether intent tracking watches it, as the last stage note or a person said.")
    watch_until: date | None = None
    latest_note: LatestStageNote | None = Field(None, description="The newest stage note, for the card's tooltip.")
    created_at: UtcDatetime
    updated_at: UtcDatetime


class CurrencyTotal(BaseModel):
    currency: str
    total: float
    count: int


class FunnelBucket(BaseModel):
    key: Literal["active", "inactive", "tofu", "mofu", "bofu", "total"]
    count: int
    weighted: list[CurrencyTotal] | None = Field(description="Value × stage probability, per currency; active and funnel buckets only.")


class PipelineSummary(BaseModel):
    buckets: list[FunnelBucket]
    needs_attention: int
    stalled: int
    overdue_close: int
    missing_close: int
    committed: int
    engagement: list[EngagementCount] = Field(description="Open deals by engagement state, every state in order.")


class DealBoard(BaseModel):
    items: list[DealCard]
    summary: PipelineSummary


class StageOption(BaseModel):
    id: str
    label: str
    color: str
    group: Literal["active", "closed"]
    probability: float | None
    stall_days: int | None


class DealOptions(BaseModel):
    stages: list[StageOption]
    funnel: dict[str, list[str]]
    visible_cards: list[str]
    stage_rules: list[PicklistOption]
    priorities: list[PicklistOption]
    healths: list[PicklistOption]
    geographies: list[PicklistOption]
    sources: list[PicklistOption]
    marketing_sources: list[PicklistOption]
    close_reasons: list[PicklistOption]
    use_cases: list[PicklistOption]
    meeting_with: list[PicklistOption]
    meeting_from: list[PicklistOption]
    meddpicc_levels: list[PicklistOption]
    meddpicc_dimensions: list[PicklistOption]
    meddpicc_definitions: list[PicklistOption] = Field(description='What each level means for each item: value "<item>:<level>", the hint is the definition.')
    email_templates: list[PicklistOption] = Field(description="Email starters: the hint's first line is the subject; {account} and {ae} are filled in.")
    zippy_documents: list[PicklistOption] = Field(description="Create with Zippy: the hint is the request; {account}, {stage}, {ae}, {value} are filled in.")
    tags: list[str]
    events: list[str]


class MeddpiccDimension(BaseModel):
    key: str
    label: str
    level: int
    flag: Flag
    scored: bool = Field(True, description="Counts in the score and the forecast. Compelling Event and Budget don't: stage rules ask for them, nothing else.")
    notes: str | None
    summary: str | None
    updated_at: UtcDatetime | None
    contact_name: str | None
    ai_reason: str | None
    ai_confidence: str | None
    supports: int | None = Field(None, description="The level Beacon AI's latest read says the notes back; None when the notes changed since, or there's been no read.")
    supports_why: str | None = None
    read_at: UtcDatetime | None = Field(None, description="When that read was made, shown beside its reason.")
    supports_sources: list[str] = Field(default_factory=list, description='Where it saw it: "Call, 2026-10-30".')


class Meddpicc(BaseModel):
    score: int | None
    forecast_category: Forecast
    green: int
    yellow: int
    red: int
    blockers: list[str]
    yellows: list[str]
    dimensions: list[MeddpiccDimension]


class Stakeholder(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    phone: str | None = None
    linkedin_url: str | None = None
    persona: str | None
    buying_role: str | None = Field(description="The part they play, from the Prospecting Agent or the migration's title rule: economic_buyer, champion, second_budget, signer or adjacent.")
    role: str | None


class StageVisit(BaseModel):
    stage: str
    label: str
    entered_at: UtcDatetime
    left_at: UtcDatetime | None
    by: PersonRef | None
    reason: str | None


class StageNoteView(BaseModel):
    id: uuid.UUID
    from_stage: str | None
    to_stage: str
    author: PersonRef | None
    note: str | None
    has_audio: bool
    transcript_status: Literal["pending", "done", "failed"] | None
    transcript_error: str | None
    reason_category: str
    competitor: str | None
    keep_watching: Literal["yes", "no", "until"]
    watch_until: date | None
    reengage_trigger: str | None
    created_at: UtcDatetime


class WatchingChange(BaseModel):
    keep_watching: Literal["yes", "no", "until"]
    watch_until: date | None = None


class DealDetail(DealCard):
    description: str | None
    first_year_acv: float | None = Field(description="What counts toward the AE's quota when it isn't the deal value; none means the value.")
    founder_role: Literal["sourced", "closed"] | None = Field(description="The CEO sourced it (the AE keeps full credit) or closed it (no quota credit).")
    qualification_reason: str | None
    meeting_booked_with: str | None
    meeting_booked_from: str | None
    external_source: str | None
    close_reason: str | None
    close_reason_detail: str | None
    isv: str | None = Field(None, description="The independent software vendor a partner deal is about (deals.qualification.isv). Only partner deals show it.")
    meddpicc: Meddpicc
    stakeholders: list[Stakeholder]
    journey: list[StageVisit]
    owner_follows_account: bool = Field(False, description="It's live and on an account, so a new AE or SDR here goes on the account too (spec 45.5).")
    other_live_deals: int = Field(0, description="The account's other live deals, which take it as well.")
    partner: str | None = Field(None, description="The partner that sourced, influenced or co-sold it (spec 46.4). Sales sees only this name.")
    first_touch_asset: str | None = Field(None, description="The asset key of the first marketing touch (deals.marketing_attribution.asset), read-only. Null when the deal has none.")
    first_touch_asset_title: str | None = Field(None, description="That asset's title when it is in the asset register.")
