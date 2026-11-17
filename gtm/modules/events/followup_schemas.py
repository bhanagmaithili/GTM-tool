"""What the follow-up and post-event review endpoints send and read."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Rating = Literal["hot", "warm", "cold"]


class FollowupRating(BaseModel):
    rating: Rating
    sequence_id: uuid.UUID
    sequence_name: str | None = None
    started_at: UtcDatetime | None = None
    people_enrolled: int = 0
    people_left_out: int = 0


class EventFollowup(BaseModel):
    """The reviewed sequence named for each rating, and what starting it did so far. Every email waits for a person in Review and send."""

    can_edit: bool
    ratings: list[FollowupRating] = []


class FollowupChange(BaseModel):
    hot: uuid.UUID | None = None
    warm: uuid.UUID | None = None
    cold: uuid.UUID | None = None


class FollowupRatingResult(BaseModel):
    rating: Rating
    sequence_id: uuid.UUID
    leads: int
    enrolled: int
    queued: int


class FollowupLeftOut(BaseModel):
    name: str
    reason: str


class FollowupStarted(BaseModel):
    ratings: list[FollowupRatingResult] = []
    left_out: list[FollowupLeftOut] = []


class PostReviewDraft(BaseModel):
    summary: str = ""
    vs_goal: dict = {}
    what_worked: list[str] = []
    what_didnt: list[str] = []
    recommendation: Literal["repeat", "drop", "change"] | None = None
    reasons: list[str] = []
    next_year_notes: str = ""


class PostReview(BaseModel):
    """The scheduled post-event review of this event: when it is due, where it stands, the draft and the decision kept on the event."""

    event_id: uuid.UUID
    status: Literal["none", "scheduled", "asked", "not_asked"]
    due_on: str | None = None
    asked_at: UtcDatetime | None = None
    reviewers: list[PersonRef] = []
    draft: PostReviewDraft | None = None
    decision: Literal["repeat", "drop", "change"] | None = None
    decision_note: str | None = None
    decided_by: PersonRef | None = None
    decided_at: UtcDatetime | None = None
    can_decide: bool = False


class PostReviewDecide(BaseModel):
    decision: Literal["repeat", "drop", "change"]
    note: str | None = Field(default=None, max_length=2000)
