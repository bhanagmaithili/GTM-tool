from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef


class GoalTarget(BaseModel):
    target: float
    effective_from: date
    reason: str | None = None
    by: PersonRef | None = None
    at: datetime


class GoalView(BaseModel):
    id: uuid.UUID
    level: str = Field(description="motion, category or channel.")
    applies_to: str = Field(description="The motion's name, the category, or the channel's name.")
    motion_id: uuid.UUID | None = None
    category: str | None = None
    channel_id: uuid.UUID | None = None
    metric: str
    metric_label: str
    measured: str
    measured_label: str
    by_date: date | None = None
    owner: PersonRef
    red_below: float
    orange_below: float
    target: float | None = Field(description="The target in effect today (None before the first one applies).")
    history: list[GoalTarget] = Field(description="Every target the goal has had, oldest first. Earlier periods are judged against the one that applied then.")
    archived: bool = False


class GoalList(BaseModel):
    items: list[GoalView]


class AppliesChoice(BaseModel):
    value: str = Field(description="What to send as applies_to: the motion's name, the category, or the channel's id.")
    label: str


class GoalOptions(BaseModel):
    """The dropdowns of the Add a goal form."""

    applies: dict[str, list[AppliesChoice]] = Field(description="The 'Applies to' list for each level.")
    people: list[PersonRef] = Field(description="Who can own a goal: the active people.")
    levels: list[str]
    categories: list[str]
    metrics: dict[str, str]
    measured: dict[str, str]
    effective_from: dict[str, str]
    red_below: float
    orange_below: float


class GoalBody(BaseModel):
    level: str
    applies_to: str = Field(description="A motion (its name or key), a category, or a channel id, by the level.")
    metric: str
    target: float = Field(ge=0)
    measured: str
    by_date: date | None = None
    effective_from: str = "period_start"
    effective_date: date | None = None
    owner_user_id: uuid.UUID
    red_below: float | None = None
    orange_below: float | None = None


class GoalChange(BaseModel):
    """What may change on a goal besides its target: who owns it and its colour thresholds. Its level, metric and measure never change (make a new goal)."""

    owner_user_id: uuid.UUID | None = None
    red_below: float | None = None
    orange_below: float | None = None


class TargetChange(BaseModel):
    target: float = Field(ge=0)
    effective_from: str = "period_start"
    effective_date: date | None = None
    reason: str | None = None


class OutputGoal(BaseModel):
    """The channel's output goal (units per period), read only here: it lives on the channel and is edited in the setup's Output goal and schedule section; it plans the slots in Plan, never a result goal."""

    label: str | None = Field(description="For example '2 per week'; None while not set.")
    units: int | None = None
    period: str | None = None
    publish_days: list[str] = Field(default_factory=list)
    create_ahead_weeks: int | None = None
    starts_on: str | None = None
    ends_on: str | None = None
    skip_holidays: bool | None = None
    new_flow: bool = Field(description="Slots are made only for a channel on the new flow (off by default).")


class ChannelGoals(BaseModel):
    category: str | None = Field(None, description="The channel's category, from the channel registry.")
    output: OutputGoal
    channel_goals: list[GoalView]
    counts_toward: list[GoalView] = Field(description="Higher-level goals (its motion, its category) that count this channel, read only. Each is its own target, not a sum of the channels'.")
