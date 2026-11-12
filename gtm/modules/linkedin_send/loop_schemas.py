"""The wire shapes of the closed loop (12 Nov 2026): what the page and the rep's Watchtower exchange with the CRM about one expected step. Ids, an address and times only."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.platform.types import UtcDatetime

Status = Literal["sent", "acked", "observed", "confirmed", "closed", "expired", "unreachable"]


class Expectation(BaseModel):
    id: uuid.UUID
    draft_id: uuid.UUID
    kind: Literal["connect", "message"]
    address: str = Field(description="The canonical address the CRM holds: lower-case /in/<slug> or /sales/lead/<id>.")
    created_at: UtcDatetime
    expires_at: UtcDatetime
    status: Status


class OpenExpectation(BaseModel):
    id: uuid.UUID
    draft_id: uuid.UUID
    kind: Literal["connect", "message"]
    address: str
    created_at: UtcDatetime
    expires_at: UtcDatetime


class OpenExpectations(BaseModel):
    items: list[OpenExpectation]


class ExpectationCreate(BaseModel):
    draft_id: uuid.UUID


class ExpectationAcked(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: str | None = Field(None, max_length=32)
    queued: int | None = Field(None, ge=0, le=100000)


class ExpectationSeen(BaseModel):
    model_config = ConfigDict(extra="ignore")
    observed_at: str | None = Field(None, description="When Watchtower saw it (ISO 8601); the step's touch is dated from this.")
    source: str = Field(max_length=64, description="What Watchtower saw: profile_flip, pending_on_page, sent_list, connections, conversation, sales_nav_flip or sales_nav_pending. An unknown value is kept as given (24 characters of a-z and _) and confirms the step all the same.")


class ExpectationState(BaseModel):
    id: uuid.UUID
    status: Status


class ExpectationAck(BaseModel):
    """The CRM's answer to an observation: confirmed is true for confirmed and already, and Watchtower may drop the item."""

    confirmed: bool
    status: Literal["confirmed", "already"]
    draft_id: uuid.UUID


class LoopState(BaseModel):
    """A LinkedIn step's ledger, for the three-hop line on its card. None when the step has no expectation."""

    status: Status
    sent_at: UtcDatetime | None = None
    acked_at: UtcDatetime | None = None
    observed_at: UtcDatetime | None = None
    confirmed_at: UtcDatetime | None = None
    closed_at: UtcDatetime | None = None
    expires_at: UtcDatetime | None = None
