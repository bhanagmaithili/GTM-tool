"""Client permissions: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Kind = Literal["quote", "logo", "case_study", "reference", "other"]
Status = Literal["requested", "granted", "declined", "withdrawn"]
EffectiveStatus = Literal["requested", "granted", "declined", "withdrawn", "expired"]


class CustomerRef(BaseModel):
    id: uuid.UUID
    name: str


class ClientPermission(BaseModel):
    id: uuid.UUID
    account: CustomerRef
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


class Signoff(BaseModel):
    """Whether a customer's sign-off for a kind of use is on record today."""

    ok: bool
    reason: str | None = None
    permission_id: uuid.UUID | None = None


class AdvocacySettings(BaseModel):
    case_study_needs_signoff: bool = Field(description="On: a case study for a customer can't be approved until a granted, unexpired case-study permission with its sign-off is on record.")


class AdvocacySettingsChange(BaseModel):
    case_study_needs_signoff: bool | None = None

