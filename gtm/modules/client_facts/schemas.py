"""Approved client facts: the API's shapes."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from gtm.platform.schemas import PersonRef

Kind = Literal["number", "claim", "quote", "date", "other"]
Status = Literal["draft", "approved", "retired"]
EffectiveStatus = Literal["draft", "approved", "retired", "expired"]
SOURCE_LINK = re.compile(r"^https?://\S+$", re.IGNORECASE)
SOURCE_ERROR = "The source must be a link that starts with http:// or https://."


def check_source(value: str | None) -> str | None:
    """A source is shown as a link and sent to Studio: only web links are accepted (never javascript: or data:). Empty clears it."""
    text = (value or "").strip()
    if text and not SOURCE_LINK.match(text):
        raise ValueError(SOURCE_ERROR)
    return value


def web_link(value: str | None) -> str | None:
    """The source when it is a web link, else None (a fact stored before this check may hold something else: it is treated as no link)."""
    text = (value or "").strip()
    return text if text and SOURCE_LINK.match(text) else None


class CustomerRef(BaseModel):
    id: uuid.UUID
    name: str


class ClientFact(BaseModel):
    id: uuid.UUID
    account: CustomerRef | None = Field(description="The CRM account it is about; empty when the customer was only typed as a name.")
    customer: str = Field(description="The customer's name for display: the account's, else the name that was typed.")
    named: bool = Field(description="False = anonymised: the customer's name is never printed in a draft or sent to Studio.")
    anonymised_name: str | None = Field(None, description="What stands in for the customer when the fact is anonymised, e.g. 'a UK payroll and HR software provider'. 'a customer' when empty.")
    external_id: str | None = Field(None, description="The ID the statement has in the list it was imported from.")
    kind: Kind
    claim: str
    value: str | None
    source_url: str | None
    status: EffectiveStatus = Field(description="What it is today: an approved fact past its end date reads 'expired'.")
    recorded_status: Status
    usable: bool = Field(description="True only for an approved fact that has not expired: the only kind content may use.")
    approver: PersonRef | None
    approval_step: str | None = Field(None, description="Where it is in its approval steps, e.g. 'Step 2 of 3: Keeper check'; empty when it has a single approval.")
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
    account_id: uuid.UUID | None = Field(None, description="Any account in the CRM. Leave out and give customer_name when the customer is not in the CRM.")
    customer_name: str | None = Field(None, max_length=200, description="A typed customer name, only used when there is no account_id.")
    named: bool = Field(True, description="False = anonymised: the customer's name is never printed in a draft or sent to Studio.")
    anonymised_name: str | None = Field(None, max_length=200, description="Anonymised facts only: what stands in for the customer's name everywhere it is sent. It must not name the customer.")
    kind: Kind = "number"
    claim: str = Field(min_length=1, max_length=500)
    value: str | None = Field(None, max_length=200)
    source_url: str | None = Field(None, max_length=2000)
    approver_id: uuid.UUID | None = Field(None, description="Who must approve it; anyone but its author when left out.")

    _source = field_validator("source_url")(check_source)
    expires_on: date | None = None
    notes: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _has_a_customer(self) -> ClientFactCreate:
        if self.account_id is None and not (self.customer_name or "").strip():
            raise ValueError("Pick a customer account or type the customer's name.")
        return self


class ClientFactChange(BaseModel):
    """Only the fields sent change; an empty text clears one. Changing what an approved fact says sends it back to draft for a new approval."""

    kind: Kind | None = None
    named: bool | None = None
    anonymised_name: str | None = Field(None, max_length=200)
    claim: str | None = Field(None, min_length=1, max_length=500)
    value: str | None = Field(None, max_length=200)
    source_url: str | None = Field(None, max_length=2000)
    approver_id: uuid.UUID | None = None

    _source = field_validator("source_url")(check_source)
    expires_on: date | None = None
    notes: str | None = Field(None, max_length=2000)


class Retire(BaseModel):
    reason: str | None = Field(None, max_length=500)


class StudioFact(BaseModel):
    id: uuid.UUID
    customer: str = Field(description="The customer's name, or 'a customer' for an anonymised fact. Quote this, never the account's name.")
    named: bool
    kind: Kind
    claim: str
    value: str | None
    source_url: str | None = Field(description="Empty for an anonymised fact: its source can name the customer.")
    confirmed: bool = Field(description="True when approved and not expired. An unconfirmed fact must never be presented as approved.")
    label: str = Field(description="'Confirmed' or 'UNCONFIRMED: do not present as approved', for the run to quote.")
    expires_on: date | None


class StudioFacts(BaseModel):
    account: CustomerRef | None = Field(description="The account asked for; empty when the facts were asked for by a typed customer name.")
    customer: str
    facts: list[StudioFact]


class UseCheck(BaseModel):
    ok: bool
    reasons: list[str] = Field(default_factory=list, description="One line per fact that may not be used, with why.")


class UseCheckRequest(BaseModel):
    fact_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
