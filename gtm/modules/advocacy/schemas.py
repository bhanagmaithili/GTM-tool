"""Client permissions: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_serializer

from gtm.platform.schemas import PersonRef

Kind = Literal["quote", "logo", "case_study", "reference", "other"]
Status = Literal["requested", "granted", "declined", "withdrawn"]
EffectiveStatus = Literal["requested", "granted", "declined", "withdrawn", "expired"]


class AdvocacyCustomerRef(BaseModel):
    id: uuid.UUID
    name: str


class PendingChange(BaseModel):
    """A change that widens use and waits for approval steps. Until it is approved the permission stays as it was."""

    summary: str = Field(description="What would change, as 'field: was -> becomes'.")
    proposed_by: PersonRef | None
    proposed_at: datetime | None
    approver: PersonRef | None = Field(description="Whose step it is.")
    step: str | None = Field(description="'Step 2 of 3: Keeper check'.")


class ClientPermission(BaseModel):
    id: uuid.UUID
    account: AdvocacyCustomerRef
    kind: Kind
    status: EffectiveStatus = Field(description="What it is today: a granted permission past its end date reads 'expired'.")
    recorded_status: Status
    granted_by_name: str | None
    granted_by_title: str | None
    scope: str | None
    granted_on: date | None
    expires_on: date | None
    evidence_url: str | None
    notes: str | None
    created_by: PersonRef | None
    created_at: datetime
    updated_at: datetime
    pending: PendingChange | None = Field(None, description="A change waiting for approval, when this kind has approval steps.")
    naming: Literal["named", "anonymised", "mixed", "unknown"] | None = Field(None, description="Marketing workspace only, left out of the answer otherwise: read from the customer's Approved facts (never stored here), whether it may be named.")
    naming_name: str | None = Field(None, description="Marketing workspace only: the name that stands in for the customer when it is anonymised, from its Approved facts.")

    @model_serializer(mode="wrap")
    def _leave_out_naming_for_sales(self, handler):
        out = handler(self)
        if self.naming is None:  # a Sales or Partnerships caller: the answer stays exactly as it was before naming existed
            out.pop("naming", None)
            out.pop("naming_name", None)
        return out


class PermissionEvent(BaseModel):
    id: uuid.UUID
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class ClientPermissionDetail(ClientPermission):
    events: list[PermissionEvent]


class ClientPermissionCreate(BaseModel):
    account_id: uuid.UUID
    kind: Kind
    status: Status = "requested"
    granted_by_name: str | None = Field(None, max_length=200)
    granted_by_title: str | None = Field(None, max_length=200)
    scope: str | None = Field(None, max_length=2000)
    granted_on: date | None = None
    expires_on: date | None = None
    evidence_url: str | None = Field(None, max_length=2000)
    notes: str | None = Field(None, max_length=2000)


class ClientPermissionChange(BaseModel):
    """Only the fields sent change; null (or empty text) clears one. The account and the kind stay (record another permission instead)."""

    status: Status | None = None
    granted_by_name: str | None = Field(None, max_length=200)
    granted_by_title: str | None = Field(None, max_length=200)
    scope: str | None = Field(None, max_length=2000)
    granted_on: date | None = None
    expires_on: date | None = None
    evidence_url: str | None = Field(None, max_length=2000)
    notes: str | None = Field(None, max_length=2000)


class CancelPending(BaseModel):
    reason: str | None = Field(None, max_length=1000)


class Signoff(BaseModel):
    """Whether a customer's sign-off for a kind of use is on record today."""

    ok: bool
    reason: str | None = None
    permission_id: uuid.UUID | None = None


class AdvocacySettings(BaseModel):
    case_study_needs_signoff: bool = Field(description="On: a case study for a customer can't be approved until a granted, unexpired case-study permission with its sign-off is on record.")
    ask_cooldown_days: int = Field(description="No new ask to the same customer for this many days after the last one (0 turns the rule off).")


class AdvocacySettingsChange(BaseModel):
    case_study_needs_signoff: bool | None = None
    ask_cooldown_days: int | None = Field(None, ge=0, le=730)


AskKind = Literal["review", "case_study", "reference", "referral", "quote", "logo", "other"]
AskStatus = Literal["asked", "agreed", "declined", "no_response", "done"]


class AdvocacyAsk(BaseModel):
    id: uuid.UUID
    account: AdvocacyCustomerRef
    kind: AskKind
    status: AskStatus
    asked_by: PersonRef | None
    asked_on: date
    contact_name: str | None
    note: str | None
    outcome_note: str | None
    outcome_on: date | None
    next_ask_allowed_on: date | None = Field(description="The first day another ask to this customer is allowed (null when the rule is off).")
    can_record: bool = Field(description="You may record how it ended: the person who asked, or an admin, while it is open.")


class AdvocacyAskCreate(BaseModel):
    account_id: uuid.UUID
    kind: AskKind
    contact_name: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=2000)
    asked_on: date | None = Field(None, description="When you asked; today if left out, never in the future.")


class AskOutcomeBody(BaseModel):
    status: Literal["agreed", "declined", "no_response", "done"]
    note: str | None = Field(None, max_length=2000)


class AskEligibility(BaseModel):
    """Whether this customer may be asked today, and if not, why and from when."""

    ok: bool
    last_asked_on: date | None = None
    last_asked_by: PersonRef | None = None
    next_allowed_on: date | None = None
    reason: str | None = None


class AskWeek(BaseModel):
    week_start: date
    asked: int
    agreed: int
    declined: int
    no_response: int
    done: int
    still_open: int


class AskReport(BaseModel):
    """Asks made each week and how they ended, newest week first."""

    weeks: list[AskWeek]
