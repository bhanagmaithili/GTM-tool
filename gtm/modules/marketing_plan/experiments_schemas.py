"""Bodies and rows of the experiments endpoints."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Decision = Literal["adopt", "drop", "extend", "repeat"]
class ExperimentGroup(BaseModel):
    """One side of a comparison: a label and the URL patterns that put a page (or a lead's landing page) in it."""

    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=80, description="What this group is, e.g. Comparison pages.")
    patterns: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=20, description="Text an address must contain, e.g. /compare/ or /vs/. Case does not matter.")


class GroupValue(BaseModel):
    label: str
    patterns: list[str]
    sessions: float | None = Field(description="GA4 sessions for the group's pages over the dates; null = No source yet.")
    crm: float | None = Field(description="The CRM-record measure for the group over the dates; null = No source yet (never a made-up zero).")
    note: str | None = Field(description="Why a value is missing, in words.")


DECISIONS = ("adopt", "drop", "extend", "repeat")


class ExperimentBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    hypothesis: str = Field(min_length=1, max_length=2000, description="What we believe will happen, and why.")
    change: str | None = Field(None, max_length=2000, description="What we are changing to test it.")
    channel_id: uuid.UUID | None = Field(None, description="A channel of this motion, when it is about one.")
    starts_on: date | None = None
    ends_on: date | None = None
    metric: str | None = Field(None, max_length=300, description="What we will watch.")
    owner_user_id: uuid.UUID | None = None
    name: str | None = Field(None, max_length=200, description="A short name shown where the hypothesis is; empty keeps the hypothesis text.")
    groups: list[ExperimentGroup] | None = Field(None, max_length=2, description="Two comparison groups, A then B.")
    crm_measure: str | None = Field(None, max_length=60, description="A CRM-record reader id, e.g. leads_by_landing_page.")


class ExperimentChange(BaseModel):
    """Only the fields sent change. A decision needs a result."""

    model_config = ConfigDict(str_strip_whitespace=True)

    hypothesis: str | None = Field(None, min_length=1, max_length=2000)
    change: str | None = Field(None, max_length=2000)
    channel_id: uuid.UUID | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    metric: str | None = Field(None, max_length=300)
    result: str | None = Field(None, max_length=4000, description="What came out.")
    decision: Decision | None = Field(None, description="Adopt it, drop it, extend the test or repeat it. Needs a result.")
    owner_user_id: uuid.UUID | None = None
    name: str | None = Field(None, max_length=200, description="A short name shown where the hypothesis is; empty keeps the hypothesis text.")
    groups: list[ExperimentGroup] | None = Field(None, max_length=2, description="Two comparison groups, A then B.")
    crm_measure: str | None = Field(None, max_length=60, description="A CRM-record reader id, e.g. leads_by_landing_page.")


class PlanExperiment(BaseModel):
    id: uuid.UUID
    motion_key: str
    channel_id: uuid.UUID | None
    channel: str | None
    hypothesis: str
    change: str | None
    starts_on: date | None
    ends_on: date | None
    metric: str | None
    result: str | None
    decision: Decision | None
    owner: PersonRef | None
    status: Literal["planned", "running", "ended", "decided"] = Field(description="Decided once a decision is set; else by the dates: planned before it starts, running until it ends, ended after.")
    name: str | None = None
    groups: list[ExperimentGroup] | None = None
    crm_measure: str | None = None
    group_values: list[GroupValue] = Field(default_factory=list, description="What each group measured over the experiment's dates; empty without groups.")
    created_at: UtcDatetime
    updated_at: UtcDatetime
