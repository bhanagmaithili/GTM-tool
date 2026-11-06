"""What the screens read of an account hold (outreach/holds.py)."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel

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


class PauseAllResult(BaseModel):
    paused: int
    skipped: int
