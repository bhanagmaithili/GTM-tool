"""What the spend lines list sends and reads. Every amount keeps its own currency; nothing is converted or added across currencies."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from gtm.modules.events.spend_schemas import SpendAmount
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

SUGGESTED_CATEGORIES = ("Booth", "Travel", "Hotel", "Meals", "Shipping", "Goodies", "Sponsorship", "Passes", "Other")


def _currency(value: str) -> str:
    value = (value or "").strip().upper()
    if not (len(value) == 3 and value.isascii() and value.isalpha()):
        raise ValueError("A currency is three letters, such as GBP, USD or INR.")
    return value


def _text(value: str | None) -> str | None:
    return (value or "").strip() or None


class SpendLineCreate(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    category: str | None = Field(default=None, max_length=60, description="Free text; the screen suggests a few.")
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(description="Any three letters (GBP, USD, INR, AED...). Never converted.")
    vendor: str | None = Field(default=None, max_length=160)
    spent_on: date | None = None
    approval_id: uuid.UUID | None = Field(default=None, description="One of this event's approval requests, when the line is about one.")

    _currency = field_validator("currency")(_currency)
    _clean = field_validator("category", "vendor")(_text)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A line needs a description.")
        return value.strip()


class SpendLineChange(BaseModel):
    """Leave a field out to keep it; description, amount and currency cannot be emptied."""

    description: str | None = Field(default=None, min_length=1, max_length=300)
    category: str | None = Field(default=None, max_length=60)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str | None = None
    vendor: str | None = Field(default=None, max_length=160)
    spent_on: date | None = None
    approval_id: uuid.UUID | None = None

    @field_validator("currency")
    @classmethod
    def _currency_if_sent(cls, value: str | None) -> str | None:
        return None if value is None else _currency(value)

    _clean = field_validator("category", "vendor")(_text)


class SpendLine(BaseModel):
    id: uuid.UUID
    description: str
    category: str | None = None
    amount: Decimal
    currency: str
    vendor: str | None = None
    spent_on: date | None = None
    approval_id: uuid.UUID | None = None
    approval_label: str | None = Field(default=None, description="The linked request, in words (kind, amount and state).")
    added_by: PersonRef | None = None


class SpendHistoryItem(BaseModel):
    id: uuid.UUID
    kind: Literal["added", "changed", "removed"]
    text: str
    by: PersonRef | None = None
    at: UtcDatetime


class ApprovalChoice(BaseModel):
    id: uuid.UUID
    label: str


class SpendLines(BaseModel):
    """The event's spend lines, one total per currency, and what can be linked to."""

    can_edit: bool
    lines: list[SpendLine]
    totals: list[SpendAmount] = Field(description="Entered lines only, one per currency, in cents. Not the approved or pending figures of the approval requests.")
    categories: list[str] = Field(description="Suggested categories; a line may use any text.")
    approvals: list[ApprovalChoice] = Field(description="This event's approval requests a line can point at.")
    history: list[SpendHistoryItem]
