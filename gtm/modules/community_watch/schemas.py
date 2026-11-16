from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

WatchKind = Literal["subreddit", "forum", "slack", "linkedin", "other"]
AnswererRole = Literal["named_answerer", "product"]


class CommunityWatchEntry(BaseModel):
    id: uuid.UUID
    name: str
    kind: WatchKind
    url: str
    keywords: str | None
    answerer_role: AnswererRole | None
    answerer: PersonRef | None = Field(description="The person named to answer here; wins over the role.")
    answerer_now: PersonRef | None = Field(description="Who a new card from here goes to today (the person, else whoever holds the role), or null when nobody is named.")
    active: bool
    updated_at: datetime


class CommunityWatchList(BaseModel):
    can_edit: bool = Field(description="Admins and the head of marketing change the list; everyone else in Marketing reads it.")
    entries: list[CommunityWatchEntry]


class CommunityWatchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: WatchKind
    url: str = Field(min_length=1, max_length=2000, description="Where the community is (a web link).")
    keywords: str | None = Field(None, max_length=2000, description="Topics to look for, one per line or comma separated.")
    answerer_role: AnswererRole | None = None
    answerer_user_id: uuid.UUID | None = None
    active: bool = True


class CommunityWatchChange(BaseModel):
    """Only the fields sent change. An empty value clears an optional one."""

    name: str | None = Field(None, max_length=200)
    kind: WatchKind | None = None
    url: str | None = Field(None, max_length=2000)
    keywords: str | None = Field(None, max_length=2000)
    answerer_role: AnswererRole | None = None
    answerer_user_id: uuid.UUID | None = None
    active: bool | None = None


class AnswerWeek(BaseModel):
    week_start: date
    answered: int
    verified: int
    unverified: int
    waiting: int = Field(description="Answered, check still to come back.")
    not_checked: int = Field(description="Answered, but the check was off or could not run. Never counted as verified.")


class AnswerCounts(BaseModel):
    weeks: list[AnswerWeek] = Field(description="Answered cards per week by when they were answered, this week first.")
