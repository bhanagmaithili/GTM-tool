"""What Watchtower and the CRM's own screens send and read for LinkedIn sending (spec 36.5 and 36.7)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gtm.modules.linkedin_send.vocabulary import DEFAULTS, HARD_MAX, MIN_DELAY_FLOOR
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
    min_version: str = Field(description="The oldest Watchtower that gets queue items.")
    update_required: bool = Field(description="This Watchtower is older than that, so /send-queue returns nothing until it's updated.")


class SendItem(BaseModel):
    item_id: uuid.UUID
    kind: Literal["connect", "message"]
    contact_id: uuid.UUID
    name: str | None
    linkedin_url: str
    text: str
    campaign_step_id: uuid.UUID | None
    send_now: bool = Field(False, description="A rep pressed Send now: it goes first, and even outside their working hours, inside the limits.")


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
    version: str | None = Field(None, max_length=40, description="Which Watchtower this is (0.3.8), kept with the rep.")


class DiagEvent(BaseModel):
    """One thing Watchtower did or saw. Only words: no message or post content."""

    model_config = ConfigDict(extra="ignore")

    at: str | None = None
    kind: str | None = Field(None, max_length=60)
    page: str | None = Field(None, max_length=60, description="The kind of LinkedIn page it was on (feed, profile, messaging, ...).")
    result: str | None = Field(None, max_length=60)
    detail: str | None = Field(None, max_length=500)
    v: str | None = Field(None, max_length=40, description="The version of the check that ran.")


class DiagBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: str | None = Field(None, max_length=40)
    events: list[DiagEvent] = Field(default_factory=list, description="Up to 200 a call; any more are ignored, never a reason to refuse the batch (12 Nov: shipped Watchtowers send up to 100, and a 422 kept every later batch from ever arriving).")

    @field_validator("events", mode="before")
    @classmethod
    def _most(cls, value: object) -> object:
        return value[:200] if isinstance(value, list) else value


class DiagResult(BaseModel):
    received: int
    kept: int
    refused: int = Field(0, description="Over this rep's 200 an hour: not kept.")


class DiagLine(BaseModel):
    at: UtcDatetime
    kind: str
    page: str | None = None
    result: str | None = None
    detail: str | None = None
    v: str | None = None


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
    min_version: str = Field(DEFAULTS["min_version"], pattern=r"^\d+\.\d+\.\d+$", description="The oldest Watchtower that gets queue items.")
    download_link: str | None = Field(None, max_length=2000, description="The Google Drive link of the Watchtower zip.")
    download_version: str | None = Field(None, pattern=r"^\d+\.\d+\.\d+$", description="Which version that file is (spec 42.4).")
    download_notes: str | None = Field(None, max_length=300, description="What's new in it, in a line or two.")
    verify_mark_sent: bool = Field(False, description="Mark sent on LinkedIn waits for Watchtower to find it before the campaign moves on. Off until Watchtower checks.")


class SendWarning(BaseModel):
    type: str
    detail: str | None
    at: UtcDatetime


class ExtStats24(BaseModel):
    """What the rep's own Watchtower says it did in its last 24 hours (X-Beacon-Stats header). Clamped numbers only."""

    window_h: int = 24
    profile_visits: int = 0
    connect_clicks: int = 0
    pending_flips: int = 0
    rows_read: int = 0
    messages: int = 0
    posted_ok: int = Field(0, description="Rows and events the CRM accepted from it, all endpoints.")
    ok_observed: int = 0
    ok_sweep: int = 0
    ok_connections: int = 0
    ok_monitor: int = 0
    ok_diag: int = 0
    failed_requests: int = 0
    failed_rows: int = 0
    dropped: int = 0
    last_ok: UtcDatetime | None = None
    reported_at: UtcDatetime = Field(description="When the CRM last got these numbers: their age.")


class RepLast24(BaseModel):
    """A rep's last 24 hours: what the CRM took in from the intake log, and what their Watchtower says it did. Admin view only."""

    received: int = Field(0, description="Rows posted by sweep, connections, monitor and observed (diag, health and events left out).")
    matched: int = 0
    dropped: int = 0
    top_drop: str | None = Field(None, description="The most common reason for dropping.")
    suggested: int = 0
    duplicate: int = 0
    last_post_at: UtcDatetime | None = None
    settled_watchtower: int = Field(0, description="LinkedIn steps logged through Watchtower in 24 hours.")
    settled_unchecked: int = Field(0, description="Steps settled on the rep's word in 24 hours.")
    ext: ExtStats24 | None = Field(None, description="Empty for a Watchtower older than 0.4.8.")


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
    version: str | None = Field(None, description="The Watchtower version they last checked in with.")
    update_required: bool = Field(False, description="That version is older than the minimum, so nothing is going out for them.")
    marked_not_found_week: int = Field(0, description="Steps they marked sent on LinkedIn that Watchtower didn't find, in the last 7 days.")
    diag: list[DiagLine] = Field(default_factory=list, description="Their last 10 Watchtower events, newest first: for whoever can edit this card, to explain a pause.")
    monitor_last_at: UtcDatetime | None = Field(None, description="When their Watchtower last sent a conversation read (its message monitor). Empty: it hasn't, or it's off.")
    watchtower_seen_at: UtcDatetime | None = Field(None, description="When their Watchtower last made any call.")
    running_read_only: bool = Field(False, description="Their Watchtower is 0.3.9 or later and was heard from in the last 3 days, so it confirms their LinkedIn steps itself.")
    confirmed_today: int = Field(0, description="LinkedIn steps Watchtower confirmed for them today (UTC).")
    confirmed_week: int = Field(0, description="And in the last 7 days.")
    last24: RepLast24 | None = Field(None, description="Their last 24 hours: for whoever can edit this card.")


class SendOverview(BaseModel):
    can_edit: bool
    limits: SendLimits
    hard_max: dict[str, int]
    people: list[SendRepView]
    download_url: str | None = Field(None, description="What Download fetches, so an admin can try it.")
    download_saved_by: PersonRef | None = None
    download_saved_at: UtcDatetime | None = None
    read_only_min_version: str = Field("0.3.9", description="The oldest Watchtower that confirms LinkedIn steps from the rep's own screen; it no longer sends.")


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
    update_required: bool = Field(False, description="Their Watchtower is older than the minimum, so nothing goes out until they update it.")
    min_version: str = Field(DEFAULTS["min_version"], description="The version to update to.")
    version: str | None = Field(None, description="The version they're on.")
    download_url: str | None = Field(None, description="Downloads the Watchtower zip straight to their computer.")
    latest_version: str | None = Field(None, description="The version the admin's file is.")
    whats_new: str | None = None
    update_available: bool = Field(False, description="A newer file than theirs is there, though theirs still sends.")


class SalesNavLine(BaseModel):
    last_sync_at: UtcDatetime | None
    calibrated: bool
    saves_on: bool


WatchtowerState = Literal["not_installed", "update_needed", "off", "running", "not_running", "resting"]


class WatchtowerCard(BaseModel):
    """Settings → Connections, for anyone: how their Watchtower is doing, from what it last told the server (spec 42.1)."""

    state: WatchtowerState
    version: str | None
    min_version: str
    checked_in_at: UtcDatetime | None
    hours: str = Field(description="When it sends: \"8 am to 6 pm US Eastern\", or \"any time\".")
    connects_today: int
    connect_cap: int
    off_reason: str | None = Field(None, description="Who turned LinkedIn sending off, when it's off.")
    download_url: str | None
    latest_version: str | None
    whats_new: str | None
    update_available: bool
    salesnav: SalesNavLine | None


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
