"""Annie's review of a rep's pause (4 Nov 2026)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.outreach.schemas import PauseBody
from gtm.platform.types import UtcDatetime


class PauseReviewBody(PauseBody):
    """One or several accounts, or one person's campaigns."""

    scope: Literal["person", "account"] = "person"
    company_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200, description="For the whole account: every open campaign there. The Accounts list sends up to 200.")
    enrollment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50, description="For this prospect: their campaign.")


class PauseSkipped(BaseModel):
    company_id: uuid.UUID | None = None
    enrollment_id: uuid.UUID | None = None
    why: str


class PauseReviewResult(BaseModel):
    batch_id: uuid.UUID
    review_status: str = Field(description="pending, or approved when an admin or the Head of Sales paused it themselves.")
    paused: int
    accounts: int
    held: int = Field(0, description="Accounts with no running campaign, held for the rep instead: nothing new starts or is written for them until the resume date or they resume.")
    skipped: list[PauseSkipped]


class PausedPerson(BaseModel):
    pause_id: uuid.UUID
    contact_id: uuid.UUID
    name: str
    campaign: str | None


class PauseToReview(BaseModel):
    """One rep's pause, everyone it paused at once."""

    batch_id: uuid.UUID
    scope: str
    rep_id: uuid.UUID | None
    rep_name: str | None
    reason: str
    reason_label: str
    comment: str
    resume_on: str | None
    created_at: UtcDatetime
    accounts: list[str]
    people: list[PausedPerson]


class ReviewDecision(BaseModel):
    note: str | None = Field(None, max_length=2000, description="Sent to the rep with a send-back.")
    mark_not_a_fit: bool = Field(False, description="On approve of a whole-account pause or hold: also mark the account Not a fit, with the rep's reason. An account with a live deal is left alone and named.")


class Approved(BaseModel):
    marked: int = Field(0, description="Accounts marked Not a fit by this approval.")
    people_rejected: int = 0
    left: list[str] = Field(default_factory=list, description="Accounts the approval did not mark, and why, one line each.")
