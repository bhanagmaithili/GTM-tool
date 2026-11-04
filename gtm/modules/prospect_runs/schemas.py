from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.prospect_runs.vocabulary import BuyingRole
from gtm.platform.types import UtcDatetime


class ContactConflict(BaseModel):
    field: str
    ours: str | None
    studio: str | None


class BacklogContact(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    email_grade: str | None
    email_status: str
    email_sendable: bool = Field(description="Graded A or B, or from before grades, which counts as B, and hasn't bounced. Anything else is kept, and never sent to.")
    phone: str | None
    phone_type: str | None
    phone_status: str
    linkedin_url: str | None
    timezone: str | None
    buying_role: str | None
    persona_match: str | None
    prospect_status: str | None
    rank: int | None
    why_this_person: str | None
    evidence_url: str | None
    role_verified_at: UtcDatetime | None
    do_not_contact: bool
    conflicts: list[ContactConflict] = Field(description="Where Studio disagrees with something a person set. The person's value stays.")


class AccountContacts(BaseModel):
    state: Literal["waiting", "finding", "done", "failed"]
    error: str | None
    ready: int
    pending: int
    thin: bool
    missing: list[str]
    notes: str | None
    prospected_at: UtcDatetime | None
    contacts: list[BacklogContact]


class ContactReview(BaseModel):
    decision: Literal["approve", "reject"] | None = None
    buying_role: BuyingRole | None = None
    reason: str | None = Field(None, max_length=500, description="Why they're rejected, if you want to say.")


class AddContact(BaseModel):
    linkedin_url: str = Field(min_length=1, max_length=500)


class FindStarted(BaseModel):
    queued: bool
    detail: str


class BackfillPreview(BaseModel):
    accounts: int = Field(description="Backlog and assigned accounts with fewer than 3 ready contacts.")
    connected: bool = Field(description="Whether the prospecting slot is set up, so a backfill can run.")


class BackfillResult(BaseModel):
    queued: int
    hours: float = Field(description="Roughly how long it takes, at 20 accounts an hour.")
