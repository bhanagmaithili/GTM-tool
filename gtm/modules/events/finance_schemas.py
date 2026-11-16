"""What the Approvals page (Finance, Marketing and admins) reads: each request with a short summary of its event."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.events.schemas import DecisionView, DocumentView
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class FinanceEventSummary(BaseModel):
    """Just enough of the event to know what the money is for. Nothing from its checklist, logistics, leads, passes or accounts."""

    id: uuid.UUID
    name: str
    date_start: date | None = None
    date_end: date | None = None
    organiser: str | None = None
    city: str | None = None
    location: str | None = None


class FinanceApproval(BaseModel):
    id: uuid.UUID
    event: FinanceEventSummary
    kind: str
    status: str
    amount_cents: int | None = None
    currency: str
    purpose: str | None = None
    vendor: str | None = None  # who is paid; the event's organiser when the request names no one else
    note: str | None = None
    requested_by: PersonRef | None = None
    created_at: UtcDatetime
    decided_at: UtcDatetime | None = None
    outcome: str | None = None
    # Each answer, with who and when; a comment is listed too (its word is "comment").
    decisions: list[DecisionView] = []
    still_needed: list[PersonRef] = []
    can_decide: bool = False
    # The event's files, as Drive links; read only.
    documents: list[DocumentView] = []


class FinanceApprovals(BaseModel):
    items: list[FinanceApproval]
    waiting: int = 0
    total: int = 0


class FinanceComment(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


FinanceFilter = Literal["waiting", "all"]
