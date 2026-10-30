"""What Sourcing's pages and Settings → Agents & Workflows read and send."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.sourcing.vocabulary import Motion, Section
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

RunStatus = Literal["queued", "running", "succeeded", "failed"]
QueueSort = Literal["default", "icp_fit", "intent", "company", "newest"]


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


class QueueRow(BaseModel):
    id: uuid.UUID
    section: Section
    motion: Motion
    domain: str
    company_name: str
    company_id: uuid.UUID | None
    status: str
    verdict: str | None
    tier: str | None
    icp_fit: int | None
    intent: int | None
    confidence: str | None
    lead_package: str | None
    source_id: str | None
    channel: str | None
    exa_fallback: bool
    possible_duplicate: bool
    duplicate_of_id: uuid.UUID | None
    duplicate_of_name: str | None
    is_test: bool
    returning: bool
    run_id: str | None
    routing_notes: list[dict[str, Any]]
    hq: str | None
    category: str | None
    fit_type: str | None
    money: str | None
    employees: str | None
    route: str | None
    reason: str | None
    source_url: str | None
    personas: list[str]
    key_signals: list[str]
    careers: dict[str, Any] | None
    round: int | None
    created_at: UtcDatetime


class QueuePage(BaseModel):
    items: list[QueueRow]
    total: int
    limit: int
    offset: int


class SourcedAccountDetail(QueueRow):
    research: dict[str, Any]
    research_history: list[dict[str, Any]]
    past_context: dict[str, Any] | None
    review_after: date | None
    ignore_reason: str | None


class QueueFacets(BaseModel):
    verdicts: list[str]
    tiers: list[str]
    fit_types: list[str]
    sources: list[str]
    rounds: list[int]


class MotionOverview(BaseModel):
    motion: Motion
    label: str
    pending_review: int
    resubmitted: int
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
    connected: bool = Field(description="The CRM has credentials for Studio.")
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


class ExclusionWindows(BaseModel):
    not_a_fit: int
    review_later: int
    churned: int
    cold: int
    closed_lost: int
    on_hold: int
    backlog_floor: int


class SourcingSettingsView(BaseModel):
    can_edit: bool
    connected: bool
    schedule_allowed: bool = Field(description="Scheduled runs can fire here: production, or a non-production environment that opted in.")
    test_defaults: dict[str, int]
    slots: list[SlotRead]
    motions: list[MotionSettings]
    windows: ExclusionWindows


class MotionChange(BaseModel):
    target_qualified: int | None = Field(default=None, ge=1, le=500)
    max_researched: int | None = Field(default=None, ge=1, le=2000)
    max_rounds: int | None = Field(default=None, ge=1, le=50)
    run_time: str | None = None
    timezone: str | None = None
    sources: list[str] | None = None
    enabled: bool | None = None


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
    enabled: bool | None = None
    schedule: str | None = None
    kind: Literal["workflow", "agent"] | None = None


class SlotCreate(BaseModel):
    key: str = Field(min_length=1, max_length=48)
    kind: Literal["workflow", "agent"] = "workflow"
    studio_id: str | None = None
    schedule: str | None = None


class SlotCheck(BaseModel):
    ok: bool | None = Field(description="True: Studio knows this ID. False: it doesn't. None: it couldn't be checked.")
    message: str
