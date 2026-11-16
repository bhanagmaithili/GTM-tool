from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Tier = Literal["tier_1", "tier_2", "tier_3"]


class TierChange(BaseModel):
    tier: Tier | None = Field(description="None takes the account off the hunt list.")
    reason: str = Field(min_length=1, max_length=2000, description="Why; kept in the tier log.")


class Exclusion(BaseModel):
    reason: str | None = Field(None, max_length=2000, description="Why to leave this account out; empty puts it back.")


class HuntRow(BaseModel):
    account_id: uuid.UUID
    name: str
    domain: str
    tier: Tier
    owner_name: str | None
    approved_by: str | None = Field(description="Who approved the list entry; None while it waits for approval.")
    approved_at: datetime | None
    excluded: bool = Field(description="Shown greyed and left out of the LinkedIn export.")
    excluded_reasons: list[str] = Field(description="A person's reason and/or what the CRM knows: Customer, Open deal, Not a fit, Do not disturb.")
    last_change: str | None = Field(description="The latest tier log line, in words.")


class HuntList(BaseModel):
    rows: list[HuntRow]
    tier_1_total: int
    approved: int
    excluded: int


class LogLine(BaseModel):
    kind: str
    text: str
    by_name: str | None
    at: datetime


class SetupResult(BaseModel):
    tier: Tier | None
    tasks_created: int = Field(description="Setup tasks made for a first Tier 1; 0 when they already existed.")
