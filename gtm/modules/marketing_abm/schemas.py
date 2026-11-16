from __future__ import annotations

import uuid
from datetime import date, datetime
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


class CoverageRow(BaseModel):
    account_id: uuid.UUID
    name: str
    domain: str
    touches: int = Field(description="Our touches that week (mail sent, calls, LinkedIn, WhatsApp), as the account timeline counts them. Meetings are counted apart.")
    replies: int = Field(description="Replies from their people that week.")
    meetings: int = Field(description="Meetings held that week.")
    signals: int = Field(description="Intent signals that reached the account's timeline that week.")
    roles_touched: list[str] = Field(description="Buying roles (role tag, else persona) of the people touched or replying that week.")
    roles_missing: list[str] = Field(description="Required roles (economic buyer, champion) nobody was in touch with that week.")


class CoverageReport(BaseModel):
    week: date = Field(description="The Monday the week starts.")
    week_end: date
    rows: list[CoverageRow]
    touches: int
    replies: int
    meetings: int
    signals: int
    untouched: int = Field(description="Tier 1 accounts with no touch, reply or meeting that week.")


class ProposalRow(BaseModel):
    id: uuid.UUID
    action: Literal["keep", "replace", "add"]
    company_id: uuid.UUID | None = Field(description="The account it names; empty when no single account matched.")
    account_name: str
    domain: str | None
    replaces_name: str | None = Field(description="Replace: the Tier 1 account that makes way.")
    reason: str
    evidence_url: str | None
    status: Literal["pending", "approved", "declined"]


class ProposalList(BaseModel):
    rows: list[ProposalRow]
    can_run: bool = Field(description="False until the Propose Tier 1 changes audit has a Studio agent id and is on.")
    why_not: str | None = None
    can_decide: bool = Field(description="This person may approve or decline (the first forty are an admin's).")
    tier1_count: int
    first_list: int


class ProposalDecision(BaseModel):
    approve: bool
