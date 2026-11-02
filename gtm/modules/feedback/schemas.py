"""Feedback as its reviewers read it, and what a sender gets back."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

FeedbackStatus = Literal["new", "in_progress", "done"]


class FeedbackSent(BaseModel):
    id: uuid.UUID


class FeedbackSummary(BaseModel):
    """What the sidebar needs: whether this person sees the page, and how many are new. Zero for everyone else."""

    can_review: bool
    new: int


class FeedbackItem(BaseModel):
    id: uuid.UUID
    sender: str | None = Field(description="Always the real person, even when they were viewing as someone.")
    viewing_as: str | None = Field(description="Who they were viewing as when they sent it.")
    page: str
    text: str | None
    has_audio: bool
    transcript: str | None
    transcript_status: Literal["pending", "done", "failed"] | None
    transcript_error: str | None
    status: FeedbackStatus
    note: str | None
    handled_by: str | None
    handled_at: UtcDatetime | None
    created_at: UtcDatetime


class FeedbackCounts(BaseModel):
    new: int
    in_progress: int
    done: int


class FeedbackList(BaseModel):
    items: list[FeedbackItem]
    total: int
    limit: int
    offset: int
    counts: FeedbackCounts


class FeedbackChange(BaseModel):
    """Either or both. A blank note clears it."""

    status: FeedbackStatus | None = None
    note: str | None = Field(default=None, max_length=2_000)
