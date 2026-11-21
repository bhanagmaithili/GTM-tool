from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef


class ReviewWindow(BaseModel):
    kind: str
    label: str
    tz: str = Field(description="The time zone the days are counted in: the viewer's own when the page sent one, else the workspace's.")
    start: date
    end: date
    options: list[tuple[str, str]] = Field(description="The windows this tab offers, as (kind, label).")
    remembered: str = Field(description="What this person picked last (the default the first time).")


class RepTarget(BaseModel):
    user_id: uuid.UUID
    plan_role: str
    target: int = Field(description="Qualified meetings: the plan's weekly target on the weekly tab, its monthly target on the monthly one.")
    per: str = Field(description="'week' or 'month'.")
    count: int | None = Field(None, description="Qualified meetings held in the window, only when the window is a whole Monday-to-Sunday week or month.")


class LikelyDeal(BaseModel):
    id: uuid.UUID
    name: str
    ae: PersonRef | None
    value: float | None
    currency: str
    stage: str
    stage_label: str
    days_in_stage: int | None = Field(description="Calendar days.")
    state: str = Field(description="Engagement state.")
    state_label: str
    trend: str | None = Field(None, description="Engagement trend over the last weeks: up, flat or down.")
    last_rep_at: str | None
    last_client_at: str | None
    close_date: date | None
    forecast: str | None = Field(description="commit, best_case or pipeline, from the MEDDPICC checks.")
    momentum: str | None
    flags: list[str]
    sentiment: str | None
    score: float
    reasons: list[str] = Field(description="What put it here, in words.")
    always: bool = Field(description="In a stage that is always listed (POC, commercial, workshop/MSA).")


class StageCell(BaseModel):
    stage: str
    label: str
    deals: int
    avg_days: float | None
    limit_days: int | None = Field(description="The stage limit in calendar days (business days x 7/5).")
    past_limit: int
    value: float = 0


class PipelineDeal(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    stage: str
    stage_label: str
    value: float | None
    currency: str
    days_in_stage: int | None
    past_limit: bool
    next_step: str | None


class RepPipeline(BaseModel):
    ae: PersonRef | None
    deals: int
    value: float = 0
    past_limit: int
    moved: int = Field(description="Stage moves into a stage in the window.")
    stages: list[StageCell]
    items: list[PipelineDeal] = Field(default_factory=list, description="The AE's deals behind the numbers, largest first.")


class SpeedRow(BaseModel):
    who: PersonRef | None = Field(description="None for the team.")
    moved: int
    median_days: float | None


class Speed(BaseModel):
    from_stage: str
    to_stage: str
    label: str
    team: SpeedRow
    reps: list[SpeedRow]


class Review(BaseModel):
    window: ReviewWindow
    targets: list[RepTarget]
    likely: list[LikelyDeal]
    pipeline: list[RepPipeline]
    speed: list[Speed]
    notes: list[str] = Field(description="What the screen could not count yet, in words.")
