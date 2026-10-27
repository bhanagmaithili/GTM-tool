"""What senders post, and the lead inbox as marketing sees it."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Status = Literal["pending", "accepted", "rejected", "duplicate", "test"]


class LeadIn(BaseModel):
    """One form submission or list row. Anything else sent with it is kept as received."""

    model_config = ConfigDict(extra="allow")

    email: str | None = Field(None, max_length=320)
    first_name: str | None = Field(None, max_length=120)
    last_name: str | None = Field(None, max_length=120)
    name: str | None = Field(None, max_length=240, description="Full name, split when first and last aren't sent.")
    company: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=300, description="The company's site or domain.")
    title: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=60)
    country: str | None = Field(None, max_length=80)
    message: str | None = Field(None, max_length=4000)
    form: str | None = Field(None, max_length=200, description="Which form, campaign or event it came from.")
    external_id: str | None = Field(None, max_length=200, description="The sender's id for the submission, so a retry isn't counted twice.")
    channel: str | None = Field(None, max_length=160, description="A marketing source to file it under instead of the key's.")


class LeadBatch(BaseModel):
    leads: list[LeadIn] = Field(min_length=1, max_length=100)


class IntakeError(BaseModel):
    index: int
    message: str


class IntakeResult(BaseModel):
    received: int
    pending: int = Field(description="New leads waiting in the inbox.")
    duplicates: int = Field(description="Already received (same submission, or the same person still waiting).")
    tests: int = Field(description="From the workspace's own domains, kept aside as tests.")
    errors: list[IntakeError] = []
    ids: list[uuid.UUID] = []


class LeadMatch(BaseModel):
    id: uuid.UUID
    name: str
    owner: str | None = None
    marketing: bool = Field(False, description="A Marketing Inbound account, where marketing's leads keep their channel.")


class InboundLead(BaseModel):
    id: uuid.UUID
    received_at: UtcDatetime
    source: Literal["api", "import"]
    sender: str | None = Field(description="The key's name, or who imported the list.")
    channel: str | None
    channel_label: str | None
    form: str | None
    email: str | None
    first_name: str | None
    last_name: str | None
    company_name: str | None
    domain: str | None
    title: str | None
    phone: str | None
    country: str | None
    message: str | None
    status: Status
    reason: str | None
    account: LeadMatch | None = Field(description="The account it went to, or the one its domain matches while pending.")
    prospect: LeadMatch | None = Field(description="The prospect it became, or the one its email matches while pending.")
    decided_by: PersonRef | None
    decided_at: UtcDatetime | None


class Inbox(BaseModel):
    items: list[InboundLead]
    total: int
    counts: dict[str, int] = Field(description="Leads in each status.")


class Decision(BaseModel):
    status: Literal["accepted", "rejected", "duplicate", "pending"]
    reason: str | None = Field(None, max_length=500)
    account_id: uuid.UUID | None = None
    prospect_id: uuid.UUID | None = None


class ImportRequest(BaseModel):
    form: str = Field(min_length=1, max_length=200, description="The event or list's name.")
    channel: str | None = Field(None, max_length=160, description="Defaults to Events, under this list's name.")
    rows: list[LeadIn] = Field(min_length=1, max_length=2000)


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="Who sends with it, e.g. Website forms.")
    channel: str = Field(min_length=1, max_length=160, description="The marketing source its leads are filed under.")


class KeyRead(BaseModel):
    id: uuid.UUID
    name: str
    channel: str
    channel_label: str
    prefix: str
    created_by: PersonRef | None
    created_at: UtcDatetime
    last_used_at: UtcDatetime | None
    revoked_at: UtcDatetime | None


class KeyCreated(KeyRead):
    key: str = Field(description="Shown once: copy it into the sender now.")
