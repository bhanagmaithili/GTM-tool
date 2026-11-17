"""Bodies and rows of the experiments endpoints."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Decision = Literal["adopt", "drop", "extend", "repeat"]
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
    created_at: UtcDatetime
    updated_at: UtcDatetime
