from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef


class MarketingReviewUnavailable(BaseModel):
    """A section whose source is not built yet: shown as "Not available yet", never an error."""

    available: bool = False
    why: str


class TileResult(BaseModel):
    label: str
    value: float | None = None
    target: float | None = None
    as_of: datetime | None = None
    source: str | None = None
    percent: float | None = Field(default=None, description="Value over target, in percent; empty with no target or no value.")


class FindingLine(BaseModel):
    id: uuid.UUID
    title: str
    severity: str
    first_seen_at: datetime
    flagged: bool = False


class PostedPiece(BaseModel):
    id: uuid.UUID
    title: str
    kind: str
    posted_at: datetime
    url: str | None = None


class BacklogCounts(BaseModel):
    accepted: int = 0
    rejected: int = 0
    running_low: bool = False


class SuggestionCounts(BaseModel):
    suggested: int = 0
    accepted: int = 0


class ChannelReview(BaseModel):
    channel_id: uuid.UUID
    name: str
    motion: str
    state: str
    result_so_far: str | None = None
    result_as_of: datetime | None = None
    tiles: list[TileResult] = Field(default_factory=list)
    findings: list[FindingLine] = Field(default_factory=list)
    posted: list[PostedPiece] = Field(default_factory=list)
    overdue_tasks: int = 0
    backlog: BacklogCounts | MarketingReviewUnavailable
    suggestions: SuggestionCounts | MarketingReviewUnavailable


class OwnerReview(BaseModel):
    owner: PersonRef | None = Field(description="None groups the channels nobody owns yet.")
    channels: list[ChannelReview]


class MarketingReviewAnswer(BaseModel):
    period: str
    window_start: date
    window_end: date
    label: str
    owners: list[OwnerReview]
    session_id: uuid.UUID | None = Field(default=None, description="Empty until the first note or action item is saved: viewing writes nothing.")
    notes: str = ""
    items: list[MarketingReviewItem]
    can_edit: bool = Field(default=True, description="False for a channel owner who is not a marketing admin: their own channels only, read-only, no notes box.")


class MarketingReviewItem(BaseModel):
    id: uuid.UUID
    channel: str | None = None
    owner_user_id: uuid.UUID | None = None
    owner_name: str | None = None
    text: str
    due_on: date | None = None
    has_task: bool = False


class MarketingPastReview(BaseModel):
    session_id: uuid.UUID
    period: str
    period_start: date
    items: int
    has_notes: bool


MarketingReviewAnswer.model_rebuild()
