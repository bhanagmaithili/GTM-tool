"""Competitor claims: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Status = Literal["draft", "approved", "retired"]
EffectiveStatus = Literal["draft", "approved", "retired", "expired"]


class CompetitorClaim(BaseModel):
    id: uuid.UUID
    competitor: str
    claim: str = Field(description="The final wording, as it may be printed.")
    source_url: str | None
    evidence: str | None
    seen_on: date
    expires_on: date = Field(description="Until when the claim is safe to use; six months after it was seen unless set.")
    external_id: str | None = Field(None, description="The ID the statement has in the list it was imported from.")
    status: EffectiveStatus = Field(description="What it is today: an approved claim past its end date reads 'expired'.")
    recorded_status: Status
    usable: bool = Field(description="True only for an approved claim that has not expired: the only kind content may use.")
    can_approve: bool = Field(description="True when you are the product reviewer or an admin and the claim is a draft.")
    approved_by: PersonRef | None
    approved_at: datetime | None
    created_by: PersonRef | None
    created_at: datetime
    updated_at: datetime


class ClaimEvent(BaseModel):
    id: uuid.UUID
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class CompetitorClaimDetail(CompetitorClaim):
    events: list[ClaimEvent]


class CompetitorClaimCreate(BaseModel):
    competitor: str = Field(min_length=1, max_length=200)
    claim: str = Field(min_length=1, max_length=500)
    source_url: str | None = Field(None, max_length=2000)
    evidence: str | None = Field(None, max_length=4000)
    seen_on: date | None = Field(None, description="When it was seen; today when left out.")
    expires_on: date | None = Field(None, description="Six months after it was seen when left out.")


class CompetitorClaimChange(BaseModel):
    """Only the fields sent change; an empty text clears source or evidence. Sending expires_on as null puts it back to six months after it was seen. Changing what an approved claim says (competitor, wording, source, end date) sends it back to draft."""

    competitor: str | None = Field(None, min_length=1, max_length=200)
    claim: str | None = Field(None, min_length=1, max_length=500)
    source_url: str | None = Field(None, max_length=2000)
    evidence: str | None = Field(None, max_length=4000)
    seen_on: date | None = None
    expires_on: date | None = None


class Retire(BaseModel):
    reason: str | None = Field(None, max_length=500)


class UseCheck(BaseModel):
    ok: bool
    reasons: list[str] = Field(default_factory=list, description="One line per claim that may not be used, with why.")
