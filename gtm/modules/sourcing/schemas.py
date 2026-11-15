"""What Sourcing's pages and Settings → Agents & Workflows read and send."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.sourcing.queue_schemas import ReturnTag, FacetOption, GateDelivery, QueueFacets, QueuePage, QueueRow, QueueSort, ReviewComment, SourcedAccountDetail  # noqa: F401
from gtm.modules.sourcing.vocabulary import IgnoreReason, Motion, Section
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

RunStatus = Literal["queued", "running", "succeeded", "failed", "failed_to_start", "no_result"]


class HealthIssue(BaseModel):
    round: int | None = None
    step: str | None = None
    type: str | None = None
    source_id: str | None = None
    tool: str | None = None
    error: str | None = None
    recovered: bool | None = None


class RunRead(BaseModel):
    id: uuid.UUID
    job_slot: str
    workflow_id: str | None
    execution_id: str | None
    status: RunStatus
    section: Section | None
    motion: Motion | None
    is_test: bool
    target_qualified: int | None
    max_researched: int | None
    max_rounds: int | None
    scheduled: bool
    started_by: PersonRef | None
    queued_at: UtcDatetime
    started_at: UtcDatetime | None
    ended_at: UtcDatetime | None
    counts: dict[str, Any]
    tokens_or_credits: dict[str, Any] | None
    health_ok: bool | None
    issues: list[HealthIssue]
    skipped: list[dict[str, Any]]
    error: str | None
    shortfall: bool = Field(description="The run ended below its target.")


class RunPage(BaseModel):
    items: list[RunRead]
    total: int
    limit: int
    offset: int


class RunStart(BaseModel):
    motion: Motion
    mock_run: bool = False
    # Only a test run may change these; a real run uses the motion's settings.
    target_qualified: int | None = Field(default=None, ge=1, le=500)
    max_researched: int | None = Field(default=None, ge=1, le=2000)
    max_rounds: int | None = Field(default=None, ge=1, le=50)


class AccountIds(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class IgnoreAccounts(AccountIds):
    reason: IgnoreReason
    review_after: date | None = Field(default=None, description="Review later only; it defaults to the workspace's window.")
    comment: str | None = None


class CommentOnAccounts(AccountIds):
    text: str = Field(min_length=1, max_length=20000)


class SkippedAccount(BaseModel):
    company: str
    reason: str


class ReviewResult(BaseModel):
    changed: int
    skipped: list[SkippedAccount]


class MotionOverview(BaseModel):
    motion: Motion
    label: str
    pending_review: int
    resubmitted: int
    agency_review: int
    possible_duplicates: int
    test_rows: int
    active_run: RunRead | None
    last_run: RunRead | None
    run_time: str
    timezone: str
    schedule_on: bool
    target_qualified: int
    max_researched: int
    max_rounds: int


class SectionOverview(BaseModel):
    section: Section
    label: str
    ignore_defaults: dict[str, date] = Field(description="When an ignored account comes back, per reason that has a window.")
    connected: bool = Field(description="The CRM has credentials for Studio.")
    waiting_note: str | None = Field(default=None, description="Partnerships only: which of its own workflows still need a webhook. Its runs wait for them and never use Sales'.")
    can_run: bool
    can_set_up: bool
    test_defaults: dict[str, int]
    motions: list[MotionOverview]


class KnownDomain(BaseModel):
    domain: str
    status: str
    reason: str
    status_date: date | None = None
    review_after: date | None = None


class SlotRead(BaseModel):
    key: str
    kind: Literal["workflow", "agent"]
    studio_id: str | None
    enabled: bool
    schedule: str
    updated_at: UtcDatetime | None
    last_run: RunRead | None
    webhook_set: bool = False
    webhook_hint: str | None = Field(None, description="Enough to recognise it. The address holds a key, so it never comes back whole.")
    max_run_minutes: int | None = None
    default_max_run_minutes: int = 180


class MotionSettings(BaseModel):
    motion: Motion
    label: str
    target_qualified: int
    max_researched: int
    max_rounds: int
    run_time: str
    timezone: str
    sources: list[str]
    enabled: bool
    exa_searches_per_run: int


class ExclusionWindows(BaseModel):
    not_a_fit: int
    review_later: int
    churned: int
    cold: int
    closed_lost: int
    on_hold: int
    backlog_floor: int


class FxRates(BaseModel):
    GBP: float = Field(gt=0)
    EUR: float = Field(gt=0)
    INR: float = Field(gt=0)


class SourcingSettingsView(BaseModel):
    can_edit: bool
    fx_rates: FxRates
    connected: bool
    schedule_allowed: bool = Field(description="Scheduled runs can fire here: production, or a non-production environment that opted in.")
    test_defaults: dict[str, int]
    slots: list[SlotRead]
    motions: list[MotionSettings]
    windows: ExclusionWindows
    partner_default_sdr: PersonRef | None = Field(default=None, description="Who a partner account gets as SDR when it has none; empty is nobody.")


class PartnerSdrChange(BaseModel):
    sdr_id: uuid.UUID | None = Field(default=None, description="Empty clears it.")


class MotionChange(BaseModel):
    target_qualified: int | None = Field(default=None, ge=1, le=500)
    max_researched: int | None = Field(default=None, ge=1, le=2000)
    max_rounds: int | None = Field(default=None, ge=1, le=50)
    run_time: str | None = None
    timezone: str | None = None
    sources: list[str] | None = None
    enabled: bool | None = None
    exa_searches_per_run: int | None = Field(default=None, ge=1, le=5000)


class WindowsChange(BaseModel):
    not_a_fit: int | None = Field(default=None, ge=0, le=120)
    review_later: int | None = Field(default=None, ge=0, le=120)
    churned: int | None = Field(default=None, ge=0, le=120)
    cold: int | None = Field(default=None, ge=0, le=120)
    closed_lost: int | None = Field(default=None, ge=0, le=120)
    on_hold: int | None = Field(default=None, ge=0, le=120)
    backlog_floor: int | None = Field(default=None, ge=0, le=100000)


class SlotChange(BaseModel):
    studio_id: str | None = None
    webhook_url: str | None = Field(None, max_length=1000, description="Empty clears it.")
    max_run_minutes: int | None = Field(None, ge=1, le=2880)
    enabled: bool | None = None
    schedule: str | None = None
    kind: Literal["workflow", "agent"] | None = None


class SlotCreate(BaseModel):
    key: str = Field(min_length=1, max_length=48)
    kind: Literal["workflow", "agent"] = "workflow"
    studio_id: str | None = None
    schedule: str | None = None


BacklogView = Literal["unassigned", "snoozed", "assigned", "dismissed"]
BacklogSort = Literal["rank", "oldest", "company"]


class BacklogUnderway(BaseModel):
    """An older account Annie approved, while its prospecting runs: it goes to the picked AE and SDR when it finishes."""

    chosen_ae: PersonRef | None = None
    chosen_sdr: PersonRef | None = None
    suggested_ae: PersonRef | None = None
    suggested_sdr: PersonRef | None = None


class BacklogRow(BaseModel):
    id: uuid.UUID
    section: Section
    motion: Motion
    domain: str
    company_name: str
    company_id: uuid.UUID | None
    status: str
    tier: str | None
    icp_fit: int | None
    intent: int | None
    intent_trend: str | None
    latest_signals: list[str]
    days_in_backlog: int | None
    suggested_ae: PersonRef | None
    assigned_ae: PersonRef | None
    assigned_at: UtcDatetime | None
    suggested_sdr: PersonRef | None = None
    assigned_sdr: PersonRef | None = None
    snoozed_until: date | None
    dismissed_reason: str | None
    high_intent: bool
    returning: bool
    contacts_ready: int = 0
    contacts_pending: int = 0
    contacts_thin: bool = False
    contacts_state: Literal["waiting", "finding", "done", "failed"] = "waiting"
    prospecting_underway: BacklogUnderway | None = Field(default=None, description="Set while an approved older account's prospecting runs.")
    requalify: ReturnTag | None = None


class BacklogPage(BaseModel):
    items: list[BacklogRow]
    total: int
    limit: int
    offset: int


class ActionItem(BaseModel):
    """An account or deal intent tracking says is hot, with nobody to act on it."""

    id: uuid.UUID
    kind: Literal["account", "deal"] = "account"
    deal_id: uuid.UUID | None = None
    alert_id: uuid.UUID | None = None
    company_name: str
    domain: str
    motion: Motion | None
    trigger: str
    why_now: str | None
    evidence_url: str | None
    suggested_ae: PersonRef | None


class ThinAccount(BaseModel):
    """Prospecting has been, and it isn't ready for a rep: fewer than 3 ready contacts, or no buyer or champion."""

    id: uuid.UUID
    company_name: str
    domain: str
    ready: int
    pending: int
    missing: list[str]


class AssignmentWindow(BaseModel):
    open: bool = Field(description="It's within two weeks of the quarter's end, so it's time to assign the backlog.")
    quarter: str
    opens_on: date
    closes_on: date


class BacklogOverview(BaseModel):
    section: Section
    unassigned: int
    snoozed: int
    assigned: int
    dismissed: int
    floor: int
    below_floor: bool
    window: AssignmentWindow
    action_items: list[ActionItem]
    thin_accounts: list[ThinAccount] = []


class SourcingBadges(BaseModel):
    """Backlog accounts needing an owner on priority, per section this person may see."""

    sales: int
    partner: int


class AssignAccounts(AccountIds):
    ae_id: uuid.UUID
    assign_anyway: bool = Field(False, description="Assign even with prospects still waiting for review; the AE decides them.")
    confirm_move: bool = Field(False, description="The person confirmed that an account moves to the other side (Sales or Partnerships). Without it, a pick that would move one is refused and nothing changes.")
    move_motion: str | None = Field(None, description="The motion the moved account takes on its new side: M1, M2 or M4 for Sales (default M1), M3 or M5 for Partnerships (default M3).")


class AssignSdr(AccountIds):
    sdr_id: uuid.UUID


class SnoozeAccounts(AccountIds):
    until: date


class DismissAccounts(AccountIds):
    reason: str = Field(min_length=1, max_length=2000)


class SlotCheck(BaseModel):
    ok: bool | None = Field(description="True: Studio knows this ID. False: it doesn't. None: it couldn't be checked.")
    message: str


class ConnectionTest(BaseModel):
    """How far a test call got, there and back."""

    state: Literal["waiting", "connected", "refused", "no_answer", "unreadable"]
    message: str
    started_at: UtcDatetime
    ended_at: UtcDatetime | None


class ConnectionView(BaseModel):
    """Whether each secret is set, never what it is."""

    token_set: bool
    token_last4: str | None
    token_created_at: UtcDatetime | None
    token_created_by: PersonRef | None
    agent_key_set: bool
    agent_secret_set: bool
    agent_user_id: str | None
    results_url: str
    last_test: ConnectionTest | None = None
    last_result_at: UtcDatetime | None = Field(None, description="When Studio's latest result was accepted, from any workflow or agent.")


class NewServiceToken(BaseModel):
    token: str = Field(description="Shown this once.")
    connection: ConnectionView


class AgentAccessChange(BaseModel):
    api_key: str | None = Field(None, max_length=500)
    api_secret: str | None = Field(None, max_length=500)
    user_id: str | None = Field(None, max_length=64)
