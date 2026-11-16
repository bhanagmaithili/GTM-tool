"""What intent tracking's screens read and send."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class AlertEvidence(BaseModel):
    url: str
    label: str | None = None


class AlertContact(BaseModel):
    name: str
    title: str | None = None
    phone: str | None = None
    email: str | None = None
    linkedin_url: str | None = None


class AlertView(BaseModel):
    id: uuid.UUID
    domain: str
    deal_id: uuid.UUID | None
    deal_name: str | None
    sourcing_account_id: uuid.UUID | None
    kind: str | None
    title: str
    deal_status: str | None
    why_now: str | None
    past_context: str | None
    suggested_next_step: str | None
    evidence: list[AlertEvidence]
    contacts: list[AlertContact]
    notify: str | None
    intent_score: int | None
    trend: str | None
    silent: bool = False
    created_at: UtcDatetime


class ResolveAlert(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class SnoozeAlert(BaseModel):
    until: date


class CheckNow(BaseModel):
    deal_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None


class CheckStarted(BaseModel):
    run_id: uuid.UUID
    domain: str


class IntentSettings(BaseModel):
    enabled: bool
    marketing_signals_enabled: bool = False
    content_reply_owner_id: uuid.UUID | None = Field(default=None, description="Marketing setting: who gets a reply task when neither the account nor the newsletter channel has a Marketing owner. Empty by default.")
    partner_intent_enabled: bool = False
    partner_nightly_cap: int = 40
    run_time: str
    timezone: str
    nightly_cap: int
    min_gap_active: int
    min_gap_other: int
    hot_every_days: int
    warm_every_days: int
    longtail_every_days: int
    client_every_days: int
    active_weekdays: list[int]
    batch_items: int
    batch_size: int


class IntentSettingsChange(BaseModel):
    enabled: bool | None = None
    marketing_signals_enabled: bool | None = None
    content_reply_owner_id: str | None = Field(default=None, description="A user id; an empty string clears it.")
    partner_intent_enabled: bool | None = None
    partner_nightly_cap: int | None = Field(default=None, ge=1, le=1000)
    run_time: str | None = None
    timezone: str | None = None
    nightly_cap: int | None = Field(default=None, ge=1, le=1000)
    min_gap_active: int | None = Field(default=None, ge=0, le=90)
    min_gap_other: int | None = Field(default=None, ge=0, le=365)
    hot_every_days: int | None = Field(default=None, ge=1, le=365)
    warm_every_days: int | None = Field(default=None, ge=1, le=365)
    longtail_every_days: int | None = Field(default=None, ge=1, le=365)
    client_every_days: int | None = Field(default=None, ge=1, le=365)
    active_weekdays: list[Annotated[int, Field(ge=0, le=6)]] | None = None
    batch_items: int | None = Field(default=None, ge=1, le=25)
    batch_size: int | None = Field(default=None, ge=1, le=25)


class IntentOverview(BaseModel):
    can_edit: bool
    schedule_allowed: bool = Field(description="Nightly runs can fire here: production, or a non-production environment that opted in.")
    settings: IntentSettings
    segments: dict[str, int] = Field(description="Accounts on the watchlist, per segment.")
    triggered: int = Field(description="Accounts waiting for a check because something happened in the last 7 days. Older flags have stopped counting.")
    triggered_by: dict[str, int] = Field(default_factory=dict, description="The same, by what happened: recotap, crm_engagement, approved, entered_stage and so on.")
    stale_flags: int = Field(0, description="Flags older than a week: still on the account until a check clears them, not counted for the queue.")
    check_failing: int = Field(0, description="Accounts whose last check came back without a result.")
    last_planned_on: str | None
