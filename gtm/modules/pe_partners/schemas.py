"""PE operating partners as the API shows them. Names start with Pe: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

PartnerStatus = Literal["active", "paused", "ended"]


class PePartner(BaseModel):
    id: uuid.UUID
    firm: str
    name: str = Field(description="The operating partner's name.")
    account: PersonRef | None = Field(description="The firm's CRM account, when one is linked (id and name).")
    status: PartnerStatus
    owner: PersonRef | None
    notes: str | None
    archived: bool
    touches: int = Field(description="How many touches are logged.")
    last_touched_on: date | None
    months_since: int | None = Field(description="Whole months since the last touch; empty when never touched.")
    due: bool = Field(description="Active and never touched, or last touched a month or more ago. A read only: nothing is sent.")
    created_at: datetime
    updated_at: datetime


class PePartnerCreate(BaseModel):
    firm: str = Field(max_length=200)
    name: str = Field(max_length=200)
    company_id: uuid.UUID | None = None
    status: PartnerStatus = "active"
    owner_id: uuid.UUID | None = Field(default=None, description="Left empty until a person is named.")
    notes: str | None = None


class PePartnerChange(BaseModel):
    firm: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    company_id: uuid.UUID | None = None
    status: PartnerStatus | None = None
    owner_id: uuid.UUID | None = None
    notes: str | None = None
    archived: bool | None = None


class PeTouch(BaseModel):
    id: uuid.UUID
    partner_id: uuid.UUID
    touched_on: date
    by: PersonRef | None
    note: str | None
    created_at: datetime


class PeTouchCreate(BaseModel):
    touched_on: date | None = Field(default=None, description="The day of the touch; today when empty. Not in the future.")
    note: str | None = None
