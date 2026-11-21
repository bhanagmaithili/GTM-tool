from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

MIN_IMPRESSIONS_OPTIONS = (50, 100, 250, 500)
SUGGESTION_OPTIONS = (3, 5, 8, 10)
MAX_KEYWORDS = 20
SetState = Literal["suggested", "approved", "rejected"]


class ResearchKeyword(BaseModel):
    keyword: str = Field(min_length=1, max_length=200)
    impressions: int = Field(0, ge=0, description="Search Console impressions over the last 12 weeks. There is no search volume, difficulty or intent: no tool for them is licensed.")
    clicks: int = Field(0, ge=0)
    source: Literal["search_console", "hand"] = "search_console"


class ResearchSetView(BaseModel):
    id: uuid.UUID
    state: SetState
    keywords: list[ResearchKeyword]
    min_impressions: int | None = None
    suggested_at: datetime | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None


class ResearchItem(BaseModel):
    run_id: uuid.UUID
    channel: str | None
    sequence_name: str
    publish_on: date | None
    slot_state: str | None
    topic: str | None
    research: ResearchSetView | None = None


class ResearchList(BaseModel):
    items: list[ResearchItem]
    channels: list[str] = Field(description="The channels on the new flow that have a slot, for the Channel dropdown.")


class ResearchSuggestIn(BaseModel):
    min_impressions: int = Field(100, description="One of 50, 100, 250, 500.")
    suggestions: int = Field(5, description="One of 3, 5, 8, 10.")
    topic: str | None = Field(None, max_length=300, description="Narrow the queries to ones that share a word with this; the slot's topic when left out.")


class ResearchKeywordsIn(BaseModel):
    keywords: list[ResearchKeyword] = Field(min_length=1, max_length=20)


class ContentPlanPeople(BaseModel):
    researchers: list[uuid.UUID]
    planners: list[uuid.UUID]
    names: dict[uuid.UUID, str]


class ContentPlanPeopleIn(BaseModel):
    researchers: list[uuid.UUID] | None = None
    planners: list[uuid.UUID] | None = None


class ContentNewFlowIn(BaseModel):
    channel: str = Field(min_length=1, max_length=120)
    on: bool


class ContentNewFlowView(BaseModel):
    channels: list[str]


class ContentPlanAccess(BaseModel):
    admin: bool
    research: bool
    plan: bool
