"""What the event spend view returns. Every amount is in its own currency (cents); nothing is converted and nothing is summed across currencies."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


LogisticsCategory = Literal["travel", "booth", "goodies", "shipping", "other"]


class SpendAmount(BaseModel):
    """One line of money: a currency and its amount in cents. A column holds one line per currency that occurs in it."""

    currency: str
    amount_cents: int


class CategorySpend(BaseModel):
    category: LogisticsCategory
    amounts: list[SpendAmount] = []


class SpendColumns(BaseModel):
    expected_cost: list[SpendAmount] = Field(default=[], description="What the event is expected to cost (the event's own figure).")
    logistics: list[CategorySpend] = Field(default=[], description="Entered logistics costs by category (travel, booth, goodies, shipping, other).")
    approved: list[SpendAmount] = Field(default=[], description="Approval requests that were APPROVED. Only these count as approved spend.")
    pending: list[SpendAmount] = Field(default=[], description="Requests still waiting for an answer (pending approval). Rejected and withdrawn requests are in neither column.")
    spend_lines: list[SpendAmount] = Field(default=[], description="Spend lines entered on the event, one per currency. Entered amounts: not approved spend, and not added to the other columns.")


class SpendEvent(SpendColumns):
    id: uuid.UUID
    name: str
    status: str
    edition_year: int | None = None
    date_start: date | None = None
    date_end: date | None = None


class EventSpend(BaseModel):
    """Per event, plus one totals row per currency. There is no 'paid' figure: payments are not read here."""

    events: list[SpendEvent]
    totals: SpendColumns
    currencies: list[str]
    years: list[int] = []


