"""What the screens read of an account hold (outreach/holds.py)."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class AccountHoldView(BaseModel):
    """An account the rep is holding because no campaign was running there."""

    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    reason: str
    reason_label: str
    comment: str
    resume_on: date | None
    created_at: UtcDatetime
    review_status: str | None = None
    placed_by: str | None = Field(default=None, description="The rep who put it on hold. Filled where the account page reads it.")


class PauseAllResult(BaseModel):
    paused: int
    skipped: int


class FitAccountView(BaseModel):
    """One card for an account that is Not a fit (or Do not contact) while someone's campaign there is still running: the rep decides once, for the whole account."""

    company_id: uuid.UUID
    company_name: str
    why: str
    people: int
    steps_waiting: int
