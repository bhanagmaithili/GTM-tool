"""Request and response shapes for the day of the event."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Rating = Literal["hot", "warm", "cold"]
Outcome = Literal["demo_scheduled", "cold", "no_show"]
TouchKind = Literal["dinner", "lunch", "coffee"]


class CaptureIn(BaseModel):
    """One booth conversation, typed on a phone."""

    name: str = Field(min_length=1, max_length=240, description="The person.")
    company: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=300)
    email: str | None = Field(None, max_length=320)
    title: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=60)
    rating: Rating
    note: str | None = Field(None, max_length=4000, description="Typed (or dictated) note.")
    source: Literal["phone", "scan", "csv"] = "phone"


class AccountMatch(BaseModel):
    id: uuid.UUID
    name: str
    owner: str | None = None
    open_deal_id: uuid.UUID | None = None
    open_deal_name: str | None = None
    open_deal_stage: str | None = None


class CaptureOut(BaseModel):
    lead_id: uuid.UUID
    existing: bool = False
    status: str
    account: AccountMatch | None = None
    assigned_to: str | None = None
    routing: str | None = Field(None, description="Why it went to that person; empty while the owner-routing switch is off.")
    deal_linked: bool = False


class EventLead(BaseModel):
    lead_id: uuid.UUID
    name: str
    company: str | None = None
    title: str | None = None
    email: str | None = None
    status: str
    rating: Rating | None = None
    note: str | None = None
    next_step: str | None = None
    next_step_due: date | None = None
    outcome: Outcome | None = None
    attended: bool | None = None
    source: str
    captured_at: datetime
    captured_by: str | None = None
    assigned_to: str | None = None
    account: AccountMatch | None = None
    suggestion: dict | None = Field(None, description="What the debrief agent proposes; a person applies it.")
    suggestion_id: uuid.UUID | None = None
    end_status: str | None = Field(None, description="How the lead ended (a word from the admin's list); empty while it is open.")
    end_status_at: datetime | None = None
    deal_id: uuid.UUID | None = Field(None, description="The deal this lead was converted to, or the open deal on its account.")
    convert_blocked: str | None = Field(None, description="Why Convert to deal can't be used now, in plain words; empty when it can.")


class LeadEdit(BaseModel):
    rating: Rating | None = None
    status: Literal["pending", "marketing_lead", "rejected"] | None = None
    outcome: Outcome | None = None
    next_step: str | None = Field(None, max_length=1000)
    next_step_due: date | None = None
    attended: bool | None = None


class TouchIn(BaseModel):
    kind: TouchKind
    note: str | None = Field(None, max_length=1000)


class GuestIn(BaseModel):
    person: str = Field(min_length=1, max_length=240)
    account_id: uuid.UUID | None = None
    prospect_id: uuid.UUID | None = None
    host_user_id: uuid.UUID | None = None
    time: datetime | None = None
    gift: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=1000)


class GuestEdit(BaseModel):
    host_user_id: uuid.UUID | None = None
    time: datetime | None = None
    gift: str | None = Field(None, max_length=200)
    gift_given: bool | None = None
    attended: bool | None = None
    lead_id: uuid.UUID | None = None
    note: str | None = Field(None, max_length=1000)


class Guest(BaseModel):
    id: uuid.UUID
    person: str
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    host: str | None = None
    host_user_id: uuid.UUID | None = None
    time: datetime | None = None
    gift: str | None = None
    gift_given: bool = False
    attended: bool | None = None
    lead_id: uuid.UUID | None = None
    note: str | None = None


class TodayEvent(BaseModel):
    id: uuid.UUID
    name: str
    date_start: date | None = None
    date_end: date | None = None
    location: str | None = None


class DuringSettings(BaseModel):
    owner_routing_on: bool = False


class DebriefView(BaseModel):
    event_id: uuid.UUID
    leads: list[EventLead]
    counts: dict[str, int]
    agent_ready: bool = False


class DebriefRun(BaseModel):
    transcript: str | None = Field(None, max_length=20000)
    day: date | None = None


class BriefRun(BaseModel):
    traveller_id: uuid.UUID | None = None


class BriefDraft(BaseModel):
    id: uuid.UUID
    traveller_name: str | None = None
    title: str | None = None
    sections: list[dict]
    status: str
    created_at: datetime


class Started(BaseModel):
    run_id: uuid.UUID


class LeadEnd(BaseModel):
    end_status: str | None = Field(None, max_length=60, description="A word from the end-status list, or empty to reopen the lead.")


class ConvertOut(BaseModel):
    lead_id: uuid.UUID
    deal_id: uuid.UUID
    deal_name: str
    created: bool = Field(description="False when the lead already had its deal, or the account's open deal was used.")
    end_status: str


class EndStatuses(BaseModel):
    statuses: list[str]
