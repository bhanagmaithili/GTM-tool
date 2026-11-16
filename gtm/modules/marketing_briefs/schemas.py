"""Briefs and the calendar as the API shows them. Names start with MarketingBrief / MarketingCalendar: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

BRIEF_STATUSES = ("idea", "planned", "in_progress", "ready", "done", "dropped")
BriefStatus = Literal["idea", "planned", "in_progress", "ready", "done", "dropped"]


class MarketingBriefWrite(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    program: str | None = Field(None, max_length=200, description="The motion or program, from the Marketing programs list.")
    channel: str | None = Field(None, max_length=120)
    goal: str | None = Field(None, max_length=3000)
    audience: str | None = Field(None, max_length=3000)
    due_on: date | None = None
    owner_id: uuid.UUID | None = Field(None, description="Who makes it; you, when left out.")
    status: BriefStatus = "planned"
    asset_id: uuid.UUID | None = Field(None, description="An existing asset this brief is for.")
    campaign_id: uuid.UUID | None = Field(None, description="The campaign this brief belongs to.")
    asset_kind: str | None = Field(None, max_length=40, description="Make a draft asset record of this kind and link it (when no asset_id is given).")
    source: Literal["manual", "gap_list"] = Field("manual", description="gap_list when it is made from the Motion A gap list's Create brief action.")
    source_ref: str | None = Field(None, max_length=300, description="What it was made from, e.g. the gap row's name.")


class MarketingBriefUpdate(BaseModel):
    """Only the fields sent change; null or empty text clears an optional one."""

    title: str | None = Field(None, min_length=1, max_length=300)
    program: str | None = Field(None, max_length=200)
    channel: str | None = Field(None, max_length=120)
    goal: str | None = Field(None, max_length=3000)
    audience: str | None = Field(None, max_length=3000)
    due_on: date | None = None
    owner_id: uuid.UUID | None = None
    status: BriefStatus | None = None
    asset_id: uuid.UUID | None = None
    campaign_id: uuid.UUID | None = None


class MarketingBrief(BaseModel):
    id: uuid.UUID
    title: str
    program: str | None
    channel: str | None
    goal: str | None
    audience: str | None
    due_on: date | None
    owner_id: uuid.UUID | None
    status: str
    asset_id: uuid.UUID | None
    asset_title: str | None = None
    campaign_id: uuid.UUID | None = None
    source: str
    source_ref: str | None
    task_id: uuid.UUID | None
    created_at: UtcDatetime


class MarketingBriefList(BaseModel):
    items: list[MarketingBrief]


class MarketingBriefTask(BaseModel):
    """What a brief became as a task."""

    brief_id: uuid.UUID
    task_id: uuid.UUID


class MarketingCalendarItem(BaseModel):
    kind: Literal["brief", "planned_asset", "posted_asset"] = Field(description="brief: no asset yet. planned_asset: a brief with its asset record. posted_asset: an asset that went live.")
    on: date
    title: str
    program: str | None
    channel: str | None
    status: str
    owner_id: uuid.UUID | None
    brief_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    url: str | None = None


class MarketingCalendar(BaseModel):
    start: date
    end: date
    items: list[MarketingCalendarItem]
    undated: int = Field(description="Briefs with no due date, which the calendar cannot place.")
