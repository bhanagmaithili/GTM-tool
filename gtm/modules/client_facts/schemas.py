"""Approved client facts: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Kind = Literal["number", "claim", "quote", "date", "other"]
Status = Literal["draft", "approved", "retired"]
EffectiveStatus = Literal["draft", "approved", "retired", "expired"]


class CustomerRef(BaseModel):
    id: uuid.UUID
    name: str


class ClientFact(BaseModel):
    id: uuid.UUID
    account: CustomerRef
    kind: Kind
    claim: str
    value: str | None
    source_url: str | None
    status: EffectiveStatus = Field(description="What it is today: an approved fact past its end date reads 'expired'.")
    recorded_status: Status
    usable: bool = Field(description="True only for an approved fact that has not expired: the only kind content may use.")
    approver: PersonRef | None
    approved_by: PersonRef | None
    approved_at: datetime | None
    expires_on: date | None
    notes: str | None
    created_by: PersonRef | None
    created_at: datetime
    updated_at: datetime


class FactEvent(BaseModel):
    id: uuid.UUID
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class ClientFactDetail(ClientFact):
    events: list[FactEvent]


class ClientFactCreate(BaseModel):
    account_id: uuid.UUID
    kind: Kind = "number"
    claim: str = Field(min_length=1, max_length=500)
    value: str | None = Field(None, max_length=200)
    source_url: str | None = Field(None, max_length=2000)
    approver_id: uuid.UUID | None = Field(None, description="Who must approve it; anyone but its author when left out.")
    expires_on: date | None = None
    notes: str | None = Field(None, max_length=2000)


class ClientFactChange(BaseModel):
    """Only the fields sent change; an empty text clears one. Changing what an approved fact says sends it back to draft for a new approval."""

    kind: Kind | None = None
    claim: str | None = Field(None, min_length=1, max_length=500)
    value: str | None = Field(None, max_length=200)
    source_url: str | None = Field(None, max_length=2000)
    approver_id: uuid.UUID | None = None
    expires_on: date | None = None
    notes: str | None = Field(None, max_length=2000)


class Retire(BaseModel):
    reason: str | None = Field(None, max_length=500)


class StudioFact(BaseModel):
    id: uuid.UUID
    kind: Kind
    claim: str
    value: str | None
    source_url: str | None
    confirmed: bool = Field(description="True when approved and not expired. An unconfirmed fact must never be presented as approved.")
    label: str = Field(description="'Confirmed' or 'UNCONFIRMED: do not present as approved', for the run to quote.")
    expires_on: date | None


class StudioFacts(BaseModel):
    account: CustomerRef
    facts: list[StudioFact]


class UseCheck(BaseModel):
    ok: bool
    reasons: list[str] = Field(default_factory=list, description="One line per fact that may not be used, with why.")


class UseCheckRequest(BaseModel):
    fact_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
