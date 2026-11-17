from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Platform = Literal["reddit", "slack", "linkedin", "forum", "other"]
CardStatus = Literal["new", "answered", "skipped"]


class CardAccount(BaseModel):
    id: uuid.UUID
    name: str


class CommunityCard(BaseModel):
    id: uuid.UUID
    platform: Platform
    thread_url: str
    asked_by_name: str | None
    question: str
    suggested_reply: str | None
    owner: PersonRef | None
    account: CardAccount | None
    status: CardStatus
    answer_url: str | None
    answered_at: datetime | None
    answered_by: PersonRef | None
    skip_reason: str | None
    task_id: uuid.UUID | None
    check_status: Literal["not_checked", "waiting", "verified", "unverified"] = Field("not_checked", description="Whether the answer link was checked live. Only a check result makes it verified.")
    check_label: str | None = Field(None, description="What to show about the answer link: Waiting for check, Verified live, Not verified: why, or Not checked (check is off). Null until answered.")
    created_at: datetime
    can_change: bool = Field(description="You are its owner (or an admin) and it is still new.")


class CommunityCardCreate(BaseModel):
    platform: Platform
    thread_url: str = Field(min_length=1, max_length=2000, description="Where the thread is (a web link).")
    question: str = Field(min_length=1, max_length=5000)
    asked_by_name: str | None = Field(None, max_length=200)
    suggested_reply: str | None = Field(None, max_length=5000)
    owner_id: uuid.UUID | None = Field(None, description="Who answers it; you, when left out.")
    account_id: uuid.UUID | None = Field(None, description="An account it is about, if any (read only).")


class CommunityCardChange(BaseModel):
    """Only the fields sent change, and only while the card is new. An empty value clears an optional one."""

    platform: Platform | None = None
    thread_url: str | None = Field(None, max_length=2000)
    question: str | None = Field(None, max_length=5000)
    asked_by_name: str | None = Field(None, max_length=200)
    suggested_reply: str | None = Field(None, max_length=5000)
    owner_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None


class AnsweredBody(BaseModel):
    answer_url: str = Field(min_length=1, max_length=2000, description="The link to your reply (required).")


class SkipBody(BaseModel):
    reason: str | None = Field(None, max_length=1000)


class CardWeek(BaseModel):
    week_start: date
    answered: int
    verified: int = Field(0, description="Of those answered, how many the check found live.")


class CardSummary(BaseModel):
    open: int
    answered_this_week: int
    weeks: list[CardWeek] = Field(description="Answered per week, this week first, last 8 weeks.")
