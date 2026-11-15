"""What a card or the prospect page says about an address, and what a campaign's People tab can check together (spec 38)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

CheckState = Literal["none", "checking", "verified", "different_email", "moved", "unverified", "failed"]


class EmailCheck(BaseModel):
    doubts: list[str] = Field(default_factory=list, description="Why the address looks wrong, in plain words. Empty: nothing does, so no flag.")
    state: CheckState = Field("none", description="none, checking, the last check's verdict, or failed when a check didn't finish.")
    checked_at: UtcDatetime | None = None
    grade: str | None = None
    suggested_email: str | None = None
    note: str | None = None
    decision: Literal["kept_old", "send_anyway"] | None = None
    can_check: bool = Field(False, description="A check can start: there's an address, and it hasn't been checked lately.")
    can_send_anyway: bool = Field(False, description="The last check couldn't settle it, and the rep may still choose to send. Never for a bounce.")


class FlaggedPerson(BaseModel):
    id: uuid.UUID
    name: str
    reason: str


class FlaggedPeople(BaseModel):
    """Who in a campaign has an address that looks wrong and hasn't been checked lately."""

    total: int = Field(description="Everyone flagged who can be checked now. There is no limit on how many.")
    people: list[FlaggedPerson] = Field(description="The first of them, for the list.")
    checking: int = Field(0, description="Of the last press here, how many are still to come back.")
    checked: int = Field(0, description="Of the last press here, how many have come back. Only while it's still going.")
    of: int = Field(0, description="How many the last press started. Only while it's still going.")


class FlaggedStarted(BaseModel):
    started: int = Field(description="Everyone flagged, lined up in batches of 50 a few minutes apart.")
    batches: int
    waiting_for_ai: int = Field(0, description="Left out of this press: the AI domain check has still to answer for their company and domain, and may clear the flag at no cost.")
