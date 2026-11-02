"""What Watchtower and the CRM's own screens send and read for LinkedIn sending (spec 36.5 and 36.7)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.linkedin_send.vocabulary import HARD_MAX, MIN_DELAY_FLOOR
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Mode = Literal["auto", "assisted", "off"]
AckStatus = Literal["sent", "already_connected", "not_connected", "profile_not_found", "skipped_by_rep", "limit_reached", "blocked", "failed"]


class SendToken(BaseModel):
    token: str
    expires_at: UtcDatetime


class SendHours(BaseModel):
    start: str
    end: str
    timezone: str
    weekdays_only: bool = True
    any_time: bool = False


class SendConfig(BaseModel):
    enabled: bool
    mode: Mode
    daily_connect_cap: int
    weekly_connect_cap: int
    daily_message_cap: int
    min_delay_s: int
    max_delay_s: int
    break_after: list[int] = Field(description="A longer break after this many actions, at random between the two.")
    break_s: list[int] = Field(description="How long that break lasts, in seconds, at random between the two.")
    hours: SendHours
    pending_invite_cap: int
    withdraw_after_days: int
    paused_until: UtcDatetime | None


class SendItem(BaseModel):
    item_id: uuid.UUID
    kind: Literal["connect", "message"]
    contact_id: uuid.UUID
    name: str | None
    linkedin_url: str
    text: str
    campaign_step_id: uuid.UUID | None


class SendQueue(BaseModel):
    items: list[SendItem]


class SendAck(BaseModel):
    item_id: uuid.UUID
    status: AckStatus
    detail: str | None = Field(None, max_length=2000)
    sent_at: UtcDatetime | None = None
    resolved_profile_url: str | None = Field(None, max_length=2000)


class SendEvent(BaseModel):
    type: Literal["accepted", "reply", "withdrawn"]
    linkedin_url: str = Field(max_length=2000)
    text: str | None = None
    at: str | None = None
    external_id: str = Field(min_length=1, max_length=255)


class SendEvents(BaseModel):
    events: list[SendEvent] = Field(max_length=500)


class SendEventsResult(BaseModel):
    taken: int
    duplicates: int
    unmatched: int


class SendHealth(BaseModel):
    type: Literal["warning", "captcha", "restricted", "limit_page", "failures"]
    detail: str | None = Field(None, max_length=2000)
    at: str | None = None


class SendLimits(BaseModel):
    enabled: bool
    daily_connect_cap: int = Field(ge=0, le=HARD_MAX["daily_connect_cap"])
    weekly_connect_cap: int = Field(ge=0, le=HARD_MAX["weekly_connect_cap"])
    daily_message_cap: int = Field(ge=0, le=HARD_MAX["daily_message_cap"])
    min_delay_s: int = Field(ge=MIN_DELAY_FLOOR)
    max_delay_s: int = Field(ge=MIN_DELAY_FLOOR)
    hours_start: str = Field(pattern=r"^\d{2}:\d{2}$")
    hours_end: str = Field(pattern=r"^\d{2}:\d{2}$")
    pending_invite_cap: int = Field(ge=0)


class SendWarning(BaseModel):
    type: str
    detail: str | None
    at: UtcDatetime


class SendRepView(BaseModel):
    user: PersonRef
    enabled: bool
    mode: Mode
    connects_today: int
    connects_week: int
    messages_today: int
    accepted_week: int
    waiting: int
    last_poll_at: UtcDatetime | None
    paused_until: UtcDatetime | None
    pause_reason: str | None
    warnings: list[SendWarning]
    timezone_set: str | None = Field(None, description="The zone an admin set. None follows their browser.")
    timezone_seen: str | None = Field(None, description="The zone their Watchtower last sent.")
    any_hours: bool = Field(False, description="They chose any time in Watchtower, so hours don't hold their items.")


class SendOverview(BaseModel):
    can_edit: bool
    limits: SendLimits
    hard_max: dict[str, int]
    people: list[SendRepView]


class SendRepChange(BaseModel):
    enabled: bool | None = None
    mode: Mode | None = None
    timezone_set: str | None = Field(None, max_length=64, description="An IANA zone, or null to follow their browser. Only changes when it's sent.")


class SendForMe(BaseModel):
    """What My day needs."""

    on: bool
    connected: bool = Field(description="Watchtower has checked in from this rep's browser at least once, so it can send for them.")
    mode: Mode
    approved: int
    open_linkedin: bool = Field(description="Approved steps are waiting, it's working hours, and Watchtower hasn't checked in during the last hour.")
    paused_until: UtcDatetime | None


class SendTyped(BaseModel):
    """A message a rep wrote in the LinkedIn window. Pressing Send is their approval of these exact words."""

    kind: Literal["connect", "message"]
    text: str = Field(max_length=8000)


class SentTyped(BaseModel):
    id: uuid.UUID
    note: str = Field(description="What happens next, in words for the rep.")


class SentStep(BaseModel):
    kind: str
    text: str
    status: str
    detail: str | None
    approved_at: UtcDatetime
    sent_at: UtcDatetime | None


class SendForContact(BaseModel):
    status: Literal["not_sent", "request_sent", "accepted", "replied"]
    label: str
    steps: list[SentStep]
