"""What a lead that matches an account or person already in the CRM shows on its inbox row and in Review."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class DealView(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    stage_label: str
    owner: str | None = None
    value: float | None = None
    last_activity_at: UtcDatetime | None = None


class Blocker(BaseModel):
    code: str = Field(description="dnd, hold, live_deal, in_outreach or owned: why auto-accept never takes this lead.")
    words: str


class MatchState(BaseModel):
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    account_status: str | None = Field(None, description="The account's status (cold, in outreach, customer, dnd, closed lost, ...), as the CRM stores it.")
    account_status_label: str | None = None
    account_marketing: bool = Field(False, description="A Marketing Inbound account: lead approvers may assign its people.")
    prospect_id: uuid.UUID | None = None
    prospect_name: str | None = None
    owner: str | None = Field(None, description="The account's AE, when it has one.")
    sdr: str | None = None
    dnd: bool = False
    on_hold: bool = False
    hold_by: str | None = None
    campaign: str | None = Field(None, description="The sequence the person is in now.")
    campaign_step: int | None = None
    campaign_status: str | None = None
    deals: list[DealView] = []
    blocker: Blocker | None = None


class LeadSays(BaseModel):
    source: str | None = None
    campaign: str | None = None
    form: str | None = None
    message: str | None = None
    received_at: UtcDatetime


class PersonFacts(BaseModel):
    name: str | None = None
    title: str | None = None
    email: str | None = None


class ReviewSnapshot(BaseModel):
    state: MatchState
    prospect: PersonFacts | None = None
    lead: LeadSays
    ae_assigned: bool
    sdr_assigned: bool
    last_touch_at: UtcDatetime | None = Field(None, description="The latest call, email, LinkedIn message, meeting or similar logged on the prospect.")
    last_touch_kind: str | None = None
    last_touch_by: str | None = None
    extra: dict[str, Any] = {}


class Nudge(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None = None
    created_at: UtcDatetime
    prospect_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    lead_email: str | None = None


class NudgeList(BaseModel):
    nudges: list[Nudge]
