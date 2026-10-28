from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Forecast = Literal["commit", "best_case", "pipeline"]
Flag = Literal["green", "yellow", "red"]


class AccountLink(BaseModel):
    id: uuid.UUID
    name: str


class EngagementSignal(BaseModel):
    at: UtcDatetime
    label: str = Field(description='What happened, e.g. "Email · ana@acme.com".')
    source_label: str
    detail: str = Field(description="A snippet: the AI summary, the content or the subject.")
    reason: str | None = Field(description="Why it matters, e.g. 'Client is engaging on pricing'.")


class DealCard(BaseModel):
    id: uuid.UUID
    name: str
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
    seller: EngagementSignal | None
    client: EngagementSignal | None
    commit: bool
    meddpicc_score: int | None
    forecast_category: Forecast
    source: str | None
    geography: str | None
    region: str = Field(description="India, America or Rest of the World; empty when unset.")
    is_marketing_lead: bool
    marketing_source: str | None
    use_case: list[str]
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
    email_templates: list[PicklistOption] = Field(description="Email starters: the hint's first line is the subject; {account} and {ae} are filled in.")
    zippy_documents: list[PicklistOption] = Field(description="Create with Zippy: the hint is the request; {account}, {stage}, {ae}, {value} are filled in.")
    tags: list[str]
    events: list[str]


class MeddpiccDimension(BaseModel):
    key: str
    label: str
    level: int
    flag: Flag
    notes: str | None
    summary: str | None
    updated_at: UtcDatetime | None
    contact_name: str | None
    ai_reason: str | None
    ai_confidence: str | None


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
    persona: str | None
    role: str | None


class StageVisit(BaseModel):
    stage: str
    label: str
    entered_at: UtcDatetime
    left_at: UtcDatetime | None
    by: PersonRef | None
    reason: str | None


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
    meddpicc: Meddpicc
    stakeholders: list[Stakeholder]
    journey: list[StageVisit]
