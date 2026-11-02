from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class Rate(BaseModel):
    """A share with its counts, so a reader sees "3 of 7" and not only "43%"."""

    hits: int
    of: int
    pct: float | None


class Outcome(BaseModel):
    created: int = Field(description="Deals created in the period: new pipeline.")
    created_value: float
    won: int
    won_value: float
    lost: int
    lost_value: float
    disqualified: int = Field(description="Ended before they were qualified; left out of win rate.")
    win_rate: Rate = Field(description="Won ÷ (won + lost) among deals that ended in the period.")
    win_rate_by_value: float | None
    cycle_median_days: float | None = Field(description="Days from a won deal's creation to its win: median of the period's wins.")
    cycle_p75_days: float | None
    average_won_value: float | None


class OutcomeRow(Outcome):
    key: str
    label: str


class Outcomes(BaseModel):
    period: Outcome
    previous: Outcome
    by_source: list[OutcomeRow]
    by_owner: list[OutcomeRow]
    lost_stages: list[str] = Field(description="Stages that always count as a loss.")
    lost_after_qualified_stages: list[str] = Field(description="Stages that count as a loss once the deal was qualified.")


class CohortStep(BaseModel):
    key: str
    label: str
    reached: int
    conversion: Rate = Field(description="Reached this step ÷ reached the step before.")
    median_days: float | None = Field(description="Median days from the deal's creation to reaching this step.")
    p75_days: float | None


class Cohort(BaseModel):
    month: str = Field(description="YYYY-MM the deals were created in.")
    label: str
    deals: int
    steps: list[CohortStep]
    open: int
    lost: int
    disqualified: int
    young: bool = Field(description="Too recent to judge: younger than the typical time to win.")


class Exit(BaseModel):
    after: str = Field(description="The furthest stage reached before the deal ended.")
    after_label: str
    stage: str
    stage_label: str
    deals: int


class Cohorts(BaseModel):
    steps: list[str]
    labels: list[str]
    cohorts: list[Cohort]
    total: Cohort
    exits: list[Exit]
    typical_days_to_win: float | None


class RiskReason(BaseModel):
    code: Literal["unanswered", "stuck", "overdue", "no_close_date", "no_next_meeting", "quiet", "pushed"]
    label: str


class RiskDeal(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    owner: PersonRef | None
    sdr: PersonRef | None
    stage: str
    stage_label: str
    value: float | None
    currency: str
    days_in_stage: int | None
    close_date: date | None = Field(description="The date of meeting (deals.close_date_est).")
    last_touch_at: UtcDatetime | None
    pushes: int = Field(description="How many times the date of meeting moved later.")
    reasons: list[RiskReason]


class RiskCount(BaseModel):
    code: str
    label: str
    deals: int
    value: float


class Risks(BaseModel):
    deals: list[RiskDeal]
    counts: list[RiskCount]
    open_deals: int
    quiet_days: int


class DealLine(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    owner: str | None
    sdr: str | None
    stage_label: str
    value: float | None
    currency: str
    close_date: date | None = Field(description="The date of meeting (deals.close_date_est).")
    detail: str | None = Field(description="What happened to it, e.g. \"Demo done → Qualified\" or \"+$80K\".")


class MovementBucket(BaseModel):
    key: Literal["created", "advanced", "won", "lost", "slipped", "increased", "decreased"]
    label: str
    hint: str
    deals: int
    value: float = Field(description="Deal value, or for value changes the net change.")
    items: list[DealLine]


class Movement(BaseModel):
    buckets: list[MovementBucket]


ForecastPeriod = Literal["week", "month", "quarter", "all"]


class ForecastBucket(BaseModel):
    key: str
    label: str
    deals: int
    value: float


class ForecastDeal(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    owner: PersonRef | None
    stage: str
    stage_label: str
    value: float | None
    currency: str
    close_date: date | None = Field(description="The real close date the AE set.")
    category: Literal["commit", "best_case", "pipeline"] = Field(description="The deal's MEDDPICC forecast category.")
    committed: bool = Field(description="The AE has committed to closing it.")


class ForecastRow(BaseModel):
    """One AE's or one stage's share: won so far, then the open amount closing in the period by category."""

    key: str
    label: str
    won: float
    deals: int
    value: float
    commit: float
    best_case: float
    pipeline: float


class Forecast(BaseModel):
    period: ForecastPeriod
    offset: int
    label: str
    start: date | None
    end: date | None = Field(description="The period's last day.")
    won: ForecastBucket | None = Field(description="Deals won in the period so far; none for every date.")
    won_deals: list[ForecastDeal]
    categories: list[ForecastBucket]
    committed: ForecastBucket
    by_owner: list[ForecastRow]
    by_stage: list[ForecastRow]
    deals: list[ForecastDeal] = Field(description="Open deals whose close date falls in the period, soonest first.")
    overdue: list[ForecastDeal] = Field(description="Open deals whose close date has already passed.")
    undated: list[ForecastDeal] = Field(description="Open deals in stages that expect a close date, without one.")
