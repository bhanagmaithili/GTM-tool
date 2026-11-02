"""Feedback as the board shows it, what a sender gets back, and who can use the board."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.feedback.vocabulary import FeedbackAction, FeedbackCategory, FeedbackStage
from gtm.platform.types import UtcDatetime


class FeedbackSent(BaseModel):
    id: uuid.UUID


class FeedbackSummary(BaseModel):
    """What the sidebar needs: what this person can do on the board, and how much is waiting for them. Nothing for everyone else."""

    can_see: bool
    can_review: bool
    can_approve: bool
    to_do: int
    ai_read_on: bool


class FeedbackRef(BaseModel):
    id: uuid.UUID
    heading: str


class FeedbackItem(BaseModel):
    id: uuid.UUID
    heading: str = Field(description="The title, or the start of what they said until someone gives it one.")
    sender: str | None = Field(description="Always the real person, even when they were viewing as someone.")
    viewing_as: str | None = Field(description="Who they were viewing as when they sent it.")
    page: str
    text: str | None
    has_audio: bool
    transcript: str | None
    transcript_status: Literal["pending", "done", "failed"] | None
    transcript_error: str | None
    stage: FeedbackStage
    track: Literal["priority", "roadmap"] | None
    category: FeedbackCategory | None
    title: str | None
    proposed_solution: str | None
    approved_solution: str | None
    approved_by: str | None
    approved_at: UtcDatetime | None
    due_at: UtcDatetime | None
    duplicate_of: FeedbackRef | None
    suggested_duplicate_of: FeedbackRef | None = Field(description="The AI's guess, for a reviewer to confirm. Nothing folds by itself.")
    suggested_duplicate_reason: str | None
    ai_read_at: UtcDatetime | None
    also_raised_by: list[str]
    branch: str | None
    commit_sha: str | None
    what_changed: str | None
    where_to_check: str | None
    blocked_question: str | None
    live_at: UtcDatetime | None
    comments: int
    created_at: UtcDatetime


class FeedbackCounts(BaseModel):
    review: int
    roadmap: int
    ready: int
    live: int
    closed: int


class FeedbackList(BaseModel):
    items: list[FeedbackItem]
    total: int
    limit: int
    offset: int
    counts: FeedbackCounts


class FeedbackEdit(BaseModel):
    """Any of them. A blank title or solution clears it."""

    title: str | None = Field(default=None, max_length=200)
    category: FeedbackCategory | None = None
    proposed_solution: str | None = Field(default=None, max_length=5_000)


class FeedbackMove(BaseModel):
    action: FeedbackAction


class FeedbackDuplicateOf(BaseModel):
    of: uuid.UUID


class FeedbackCommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5_000)


class FeedbackActivityItem(BaseModel):
    id: uuid.UUID
    kind: Literal["comment", "stage", "edit"]
    actor: str | None
    from_stage: FeedbackStage | None
    to_stage: FeedbackStage | None
    body: str | None
    steers: bool
    created_at: UtcDatetime


class FeedbackAccessBody(BaseModel):
    viewers: list[str] = []
    reviewers: list[str] = []
    approvers: list[str] = []


class FeedbackAccessView(FeedbackAccessBody):
    can_edit: bool
    ai_read_enabled: bool


class FeedbackAiSwitch(BaseModel):
    enabled: bool
