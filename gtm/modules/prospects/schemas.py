from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import FieldSource, HistoryEntry, PersonRef
from gtm.platform.types import UtcDatetime

ProspectSort = Literal["recent", "name_asc", "name_desc", "company_asc", "company_desc", "touched", "followup"]


class AccountRef(BaseModel):
    id: uuid.UUID
    name: str
    domain: str
    status: str | None = Field(description="The account's status; parked accounts take their prospects out of the queue.")


class ProspectListItem(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    email_verified: bool
    phone: str | None
    linkedin_url: str | None
    persona: str | None
    seniority: str | None
    timezone: str | None
    status: str | None
    sequence_status: str | None
    call_disposition: str | None
    linkedin_status: str | None
    account: AccountRef | None
    owner: PersonRef | None
    sdr: PersonRef | None
    calls: int = Field(description="Calls since the current SDR took the prospect.")
    email_opens: int
    events: list[str]
    lead_origin: str | None
    marketing_channel: str | None = Field(description="The marketing channel they came from, as stored: a key, or key:option.")
    domain_mismatch: bool = Field(description="The email's domain isn't one of the account's: check the mapping.")
    last_touch_at: UtcDatetime | None
    next_followup_at: UtcDatetime | None
    created_at: UtcDatetime


class ProspectSummary(BaseModel):
    """Counts over every prospect matching the filters, not just one page."""

    total: int
    followups_today: int
    overdue: int
    never_called: int
    called_3_plus: int
    meetings_booked: int
    emails_opened: int
    missing_email: int


class ProspectOptions(BaseModel):
    statuses: list[PicklistOption]
    personas: list[PicklistOption]
    sequence_statuses: list[PicklistOption]
    call_outcomes: list[PicklistOption]
    linkedin_statuses: list[PicklistOption]
    account_statuses: list[PicklistOption]
    events: list[str]


class PhoneNumber(BaseModel):
    number: str
    label: str | None = None


class ProspectNote(BaseModel):
    body: str
    author: str | None
    at: UtcDatetime | None


class ProspectDetail(ProspectListItem):
    first_name: str
    last_name: str
    additional_phones: list[PhoneNumber]
    status_reason: str | None
    instantly_status: str | None
    outreach_lane: str | None
    enriched_at: UtcDatetime | None
    updated_at: UtcDatetime
    provenance: dict[str, FieldSource]
    conversation_starter: str | None
    personalization_notes: str | None
    talking_points: list[str]
    notes: list[ProspectNote] = Field(description="Notes kept on the classic prospect page, newest first.")
    version: int


class ProspectPatch(BaseModel):
    """Fields edited in place on the prospect page. Status and owners have their own actions."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(description="The version the edit was based on; a mismatch answers 409.")
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, max_length=200)
    seniority: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=40)
    additional_phones: list[PhoneNumber] | None = Field(default=None, max_length=10)
    linkedin_url: str | None = Field(default=None, max_length=300)
    timezone: str | None = Field(default=None, max_length=64)


VIA_DESCRIPTION = (
    'How a classic write was made, when the activity log recorded it: "app", "upload", "bulk", "assignment", '
    '"marketing", "system" (a background job), or "backfill" (written when the activity log started).'
)


class ProspectHistoryEntry(HistoryEntry):
    """One entry in a prospect's history, merged from both change logs; a change both recorded appears once."""

    kind: Literal["created", "changed", "deleted", "status", "note"]
    actor_name: str | None = Field(default=None, description="Who, when the log kept a name but no teammate to link, such as a backfilled add's uploader.")
    via: str | None = Field(default=None, description=VIA_DESCRIPTION)
    note: str | None = Field(default=None, description="A note's text; for a backfilled add, how its uploader was worked out.")


class DeletedProspect(BaseModel):
    """A prospect deleted for good: who deleted it and when. Its history stays readable by id."""

    id: uuid.UUID
    name: str | None
    account_name: str | None
    actor: PersonRef | None
    actor_name: str | None = Field(description="Who deleted it, when there's no teammate to link.")
    via: str | None = Field(description=VIA_DESCRIPTION)
    deleted_at: UtcDatetime
