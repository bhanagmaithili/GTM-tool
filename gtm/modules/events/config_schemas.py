"""Settings -> Events: the approval order, the task switch, the lead end statuses, the cost limit and the fit thresholds (kept apart so schemas.py stays small; schemas.py re-exports these names)."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ApprovalStepIn(BaseModel):
    user_id: uuid.UUID | None = None
    role: str | None = None


class CostLimit(BaseModel):
    """The most Beacon will pay per meeting an event is expected to book; the fit check's cost gate compares against it. No amount means not set."""

    amount: Decimal | None = Field(default=None, description="Per meeting, in the currency below; empty clears the limit.")
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class EventConfig(BaseModel):
    approval_chain: dict[str, list[ApprovalStepIn]] = {}
    approval_mode: dict[str, Literal["sequence", "all"]] = {}
    tasks_enabled: bool = False
    # Emailing approvers about a request: one switch (off) and who is copied.
    approval_email_enabled: bool = False
    approval_email_cc: list[uuid.UUID] = []
    approval_email_reply_capture_enabled: bool = False
    # How an event lead can end (Events E3). "converted to deal" is always first and is set only by Convert to deal.
    lead_end_statuses: list[str] = ["converted to deal", "not interested", "no response", "closed"]
    cost_per_meeting_limit: CostLimit = CostLimit()
    # The event fit check's verdict thresholds (Settings > Events > Event fit thresholds).
    fit_go_icp: int = 15
    fit_go_tier1: int = 3
    fit_small_icp: int = 8
    fit_small_tier1: int = 1
    post_review_reviewers: list[uuid.UUID] = []  # who is asked to read a post-event review (E49-1); empty until an admin names them


class EventConfigChange(BaseModel):
    approval_chain: dict[str, list[ApprovalStepIn]] | None = None
    approval_mode: dict[str, Literal["sequence", "all"]] | None = None
    tasks_enabled: bool | None = None
    approval_email_enabled: bool | None = None
    approval_email_cc: list[uuid.UUID] | None = None
    approval_email_reply_capture_enabled: bool | None = None
    lead_end_statuses: list[str] | None = None
    cost_per_meeting_limit: CostLimit | None = None  # not sent = unchanged; an empty amount clears it
    fit_go_icp: int | None = Field(default=None, ge=0, le=100000)
    fit_go_tier1: int | None = Field(default=None, ge=0, le=100000)
    fit_small_icp: int | None = Field(default=None, ge=0, le=100000)
    fit_small_tier1: int | None = Field(default=None, ge=0, le=100000)
    post_review_reviewers: list[uuid.UUID] | None = None
