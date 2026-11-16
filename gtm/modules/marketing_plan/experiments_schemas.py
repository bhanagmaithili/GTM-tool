"""Bodies and rows of the experiments endpoints."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

class ExperimentGroup(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=80, description="The group's name, for example Comparison pages.")
    pattern: str = Field(min_length=2, max_length=160, description="The landing page path that belongs to the group, starting with /, for example /compare/* (a trailing * matches by start).")

    @field_validator("pattern")
    @classmethod
    def _path(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("A group's page pattern is a path that starts with / (for example /compare/*).")
        return value


class GroupCount(BaseModel):
    label: str
    leads: int


Decision = Literal["adopt", "drop", "extend", "repeat"]
DECISIONS = ("adopt", "drop", "extend", "repeat")


class ExperimentBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(None, max_length=200, description="A short title for the experiment.")
    hypothesis: str = Field(min_length=1, max_length=2000, description="What we believe will happen, and why.")
    change: str | None = Field(None, max_length=2000, description="What we are changing to test it.")
    channel_id: uuid.UUID | None = Field(None, description="A channel of this motion, when it is about one.")
    starts_on: date | None = None
    ends_on: date | None = None
    metric: str | None = Field(None, max_length=300, description="What we will watch.")
    groups: list[ExperimentGroup] = Field(default_factory=list, max_length=6, description="The groups compared, each a landing page path pattern.")
    crm_measure: str | None = Field(None, max_length=60, description="How the CRM measures it: leads_by_landing_page, or the key of a CRM reader. Unknown values are refused.")
    owner_user_id: uuid.UUID | None = None


class ExperimentChange(BaseModel):
    """Only the fields sent change. A decision needs a result."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(None, max_length=200)
    hypothesis: str | None = Field(None, min_length=1, max_length=2000)
    change: str | None = Field(None, max_length=2000)
    channel_id: uuid.UUID | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    metric: str | None = Field(None, max_length=300)
    groups: list[ExperimentGroup] | None = Field(None, max_length=6)
    crm_measure: str | None = Field(None, max_length=60)
    result: str | None = Field(None, max_length=4000, description="What came out.")
    decision: Decision | None = Field(None, description="Adopt it, drop it, extend the test or repeat it. Needs a result.")
    owner_user_id: uuid.UUID | None = None


class PlanExperiment(BaseModel):
    id: uuid.UUID
    motion_key: str
    channel_id: uuid.UUID | None
    channel: str | None
    name: str | None
    hypothesis: str
    change: str | None
    starts_on: date | None
    ends_on: date | None
    metric: str | None
    groups: list[ExperimentGroup]
    crm_measure: str | None
    crm_value: list[GroupCount] | None = Field(description="Leads per group in the experiment's dates when the measure is leads_by_landing_page and the groups and a start date are set; null otherwise (the page says No source yet).")
    result: str | None
    decision: Decision | None
    owner: PersonRef | None
    status: Literal["planned", "running", "ended", "decided"] = Field(description="Decided once a decision is set; else by the dates: planned before it starts, running until it ends, ended after.")
    created_at: UtcDatetime
    updated_at: UtcDatetime
