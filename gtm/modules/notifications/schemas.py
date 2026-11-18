"""What Settings → Notifications reads and saves."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

SendStatus = Literal["pending", "sending", "waiting", "sent", "failed", "skipped", "deduped", "in_digest"]


class RuleSchedule(BaseModel):
    time: str = "09:00"
    timezone: str = "America/Los_Angeles"
    weekday: int = Field(0, ge=0, le=6)


class RuleFilters(BaseModel):
    stages: list[str] = []
    motions: list[str] = []
    kinds: list[str] = []
    segments: list[str] = []
    min_score: int | None = Field(None, ge=0, le=10)
    owner: Literal["has", "none"] | None = None
    qualified_below: int | None = Field(None, ge=0, le=1000)
    workspace: Literal["sales", "partner", "marketing"] | None = Field(None, description="Only events about this workspace's work. Left empty, all.")
    dry_run: bool = Field(False, description="Deal alerts only: write what would post to the send log and send nothing.")


class RuleAudience(BaseModel):
    owner: bool = False
    ae: bool = False
    reviewers: bool = False
    attendees: bool = False
    approvers: bool = False
    copied: bool = False
    fallback: bool = False
    emails: list[str] = []
    exclude: list[str] = []


class RuleBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    event: str
    enabled: bool = True
    exclusive: bool = False
    filters: RuleFilters = RuleFilters()
    chat_space_id: uuid.UUID | None = Field(None, description="Where Sales posts (and the only place for a rule with one side).")
    chat_space_by_workspace: dict[Literal["partner", "marketing"], uuid.UUID | None] = Field(default_factory=dict, description="Where the Partnerships and Marketing sides post. A side left out posts where it always has.")
    send_email: bool = False
    recipients: RuleAudience = RuleAudience()
    tags: RuleAudience = RuleAudience()
    timing: Literal["instant", "digest"] = "instant"
    schedule: RuleSchedule = RuleSchedule()
    dedupe_hours: int = Field(0, ge=0, le=8760)
    followup_hours: int | None = Field(None, ge=1, le=720)
    chat_template: str = Field("", max_length=5000)
    email_subject: str = Field("", max_length=500)
    email_template: str = Field("", max_length=5000)


class RuleView(RuleBody):
    id: uuid.UUID
    key: str | None
    last_run_on: str | None
    problem: str | None = Field(None, description="What will stop this rule reaching anyone, if anything.")


class RuleSwitch(BaseModel):
    enabled: bool


class SpaceBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    webhook_url: str | None = Field(None, max_length=1000, description="Left out, the saved one stays. It's never read back.")
    late_alert_emails: list[str] | None = Field(None, max_length=10, description="Partnership leads space only: who its 24-hour alert tags. Left out, the saved list stays.")


class SpaceView(BaseModel):
    id: uuid.UUID
    key: str | None
    name: str
    enabled: bool
    has_webhook: bool
    uses_server_webhook: bool = Field(description="Still on the server's GOOGLE_CHAT_WEBHOOK_URL, until one's pasted here.")
    allowed_here: bool = Field(description="Whether this environment may post to it.")
    late_alert_emails: list[str] = Field(default_factory=list, description="Who the Partnership leads 24-hour alert tags; empty = the partner SDR and the partner reviewers.")


class SpaceTest(BaseModel):
    ok: bool
    detail: str


class SettingsBody(BaseModel):
    paused: bool = False
    intent_silent_mode: bool = True
    fallback_emails: list[str] = []
    sales_reviewers: list[str] = []
    partner_reviewers: list[str] = []
    sender_mailbox: str | None = None
    chat_user_ids: dict[str, str] = {}


class SenderOption(BaseModel):
    email: str
    label: str


class EventView(BaseModel):
    key: str
    label: str
    description: str
    tokens: list[str]
    scheduled: str | None
    built_in: bool = Field(False, description="The CRM writes the message; the rule only chooses whether it posts and where.")
    sides: bool = Field(False, description="The space can be chosen per side (Sales, Partnerships, Marketing).")


class NotificationsOverview(BaseModel):
    can_edit: bool
    production: bool
    settings: SettingsBody
    report_sender: str | None
    sender_options: list[SenderOption]
    spaces: list[SpaceView]
    rules: list[RuleView]
    events: list[EventView]
    side_defaults: dict[str, uuid.UUID | None] = Field(default_factory=dict, description="Where a side posts when a rule leaves it unchosen: workspace -> space id.")
    failed_last_day: int = 0


class SendView(BaseModel):
    id: uuid.UUID
    rule_id: uuid.UUID | None
    rule_name: str
    event: str
    channel: str
    space_name: str | None
    recipients: list[str]
    subject: str | None
    body: str
    status: SendStatus
    error: str | None
    is_test: bool
    created_at: UtcDatetime
    sent_at: UtcDatetime | None


class SendPage(BaseModel):
    items: list[SendView]
    total: int
    limit: int
    offset: int


class QueuedTest(BaseModel):
    queued: int
    detail: str


JsonDict = dict[str, Any]
