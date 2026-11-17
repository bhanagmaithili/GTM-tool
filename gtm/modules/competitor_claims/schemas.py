"""Competitor claims: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

import re

from pydantic import BaseModel, Field, field_validator, model_validator

from gtm.platform.schemas import PersonRef

SOURCE_LINK = re.compile(r"^https?://\S+$", re.IGNORECASE)
SOURCE_ERROR = "The source must be a link that starts with http:// or https://."


def check_source(value: str | None) -> str | None:
    """A source is shown as a link and sent to Studio: only web links are accepted (never javascript: or data:). Empty clears it."""
    text = (value or "").strip()
    if text and not SOURCE_LINK.match(text):
        raise ValueError(SOURCE_ERROR)
    return value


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

    _source = field_validator("source_url")(check_source)

    @model_validator(mode="after")
    def _ends_after_seen(self):
        if self.seen_on and self.expires_on and self.expires_on < self.seen_on:
            raise ValueError("The end date can't be before the day it was seen.")
        return self


class CompetitorClaimChange(BaseModel):
    """Only the fields sent change; an empty text clears source or evidence. Sending expires_on as null puts it back to six months after it was seen. Changing what an approved claim says (competitor, wording, source, end date) sends it back to draft."""

    competitor: str | None = Field(None, min_length=1, max_length=200)
    claim: str | None = Field(None, min_length=1, max_length=500)
    source_url: str | None = Field(None, max_length=2000)
    evidence: str | None = Field(None, max_length=4000)
    seen_on: date | None = None
    expires_on: date | None = None

    _source = field_validator("source_url")(check_source)


class ClaimRetire(BaseModel):
    reason: str | None = Field(None, max_length=500)


class ClaimUseCheck(BaseModel):
    ok: bool
    reasons: list[str] = Field(default_factory=list, description="One line per claim that may not be used, with why.")
