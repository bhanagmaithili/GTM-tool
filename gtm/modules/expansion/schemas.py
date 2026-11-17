"""Expansion records: the API's shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Kind = Literal["go_live", "milestone", "renewal"]
PlayStatus = Literal["proposed", "accepted", "declined"]


class ExpansionCustomer(BaseModel):
    id: uuid.UUID
    name: str


class ExpansionMilestone(BaseModel):
    id: uuid.UUID
    account: ExpansionCustomer
    kind: Kind
    title: str
    happened_on: date | None
    due_on: date | None
    notes: str | None
    source: Literal["manual", "closed_won", "roster"] = Field(description="'closed_won' when a Closed Won deal raised it; 'roster' when the client roster loaded it.")
    play_id: uuid.UUID | None = Field(None, description="The play card a go-live raised.")
    created_by: PersonRef | None
    created_at: datetime


class ExpansionMilestoneCreate(BaseModel):
    account_id: uuid.UUID
    kind: Kind
    title: str = Field(min_length=1, max_length=200)
    happened_on: date | None = None
    due_on: date | None = Field(None, description="A renewal's date.")
    notes: str | None = Field(None, max_length=4000)


class ExpansionMilestoneChange(BaseModel):
    """Only the fields sent change; an empty value clears one."""

    title: str | None = Field(None, max_length=200)
    happened_on: date | None = None
    due_on: date | None = None
    notes: str | None = Field(None, max_length=4000)


class ExpansionPlayEvent(BaseModel):
    id: uuid.UUID
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class ExpansionPlay(BaseModel):
    id: uuid.UUID
    account: ExpansionCustomer
    milestone: ExpansionMilestone
    title: str
    status: PlayStatus
    task_id: uuid.UUID | None
    trigger: str = Field("go_live", description="What raised the card: the go-live, or a later moment the daily check found.")
    deal_id: uuid.UUID | None = Field(None, description="The expansion deal accepting made, for the account's owner.")
    draft_id: uuid.UUID | None = Field(None, description="The draft email waiting on the owner's Review & send. Never sent by itself.")
    handed_to: PersonRef | None = Field(None, description="Who the expansion deal was handed to: the deal's owner. Empty until the play is accepted.")
    handed_on: datetime | None = Field(None, description="When the play was handed over (the hand-over line in its log). Empty until the play is accepted.")
    decided_by: PersonRef | None
    decided_on: date | None
    decision_note: str | None
    created_at: datetime


class ExpansionPlayDetail(ExpansionPlay):
    events: list[ExpansionPlayEvent]


class PlayDecision(BaseModel):
    note: str | None = Field(None, max_length=2000, description="Why; required when declining.")


class ExpansionSyncResult(BaseModel):
    customers_seen: int
    milestones_added: int
    plays_added: int


class ExpansionSettings(BaseModel):
    auto_sync: bool = Field(description="Whether the daily sweep looks for new Closed Won customers by itself (off until an admin turns it on).")
    daily_check: bool = Field(False, description="Whether the daily check raises a play card for an anniversary or a coming renewal by itself (off until an admin turns it on).")


class ExpansionSettingsChange(BaseModel):
    auto_sync: bool | None = None
    daily_check: bool | None = None
