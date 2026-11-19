from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class AuditRunView(BaseModel):
    id: uuid.UUID
    status: Literal["running", "succeeded", "failed"]
    started_at: UtcDatetime
    ended_at: UtcDatetime | None
    summary: str | None
    error: str | None
    found: int
    new_found: int
    fixed: int


class AuditRow(BaseModel):
    key: str
    name: str
    kind: Literal["studio", "crm_report"]
    motion_key: str | None
    motion_name: str | None
    mode: str | None
    agent_id: str | None
    channel: str | None
    enabled: bool
    slot: str | None = Field(None, description="The name the rest of the CRM calls it by, e.g. marketing.audit.site.")
    schedule: Literal["manual", "daily", "weekly", "monthly", "before_event", "before_publish", "after_posted", "after_import", "after_event", "after_deploy"] = "manual"
    schedule_day: int | None = Field(None, description="Weekly only: 0 Monday to 6 Sunday.")
    owner_id: uuid.UUID | None = Field(None, description="Who its findings go to first.")
    owner_name: str | None = None
    watch: str | None = Field(None, description="The community scout's watch list, one per line.")
    can_run: bool
    blocked_reason: str | None = Field(description="Why Run audit is disabled, in words.")
    open_findings: int
    flagged: int = Field(description="Findings marked Fixed because a later run no longer showed them: someone should check.")
    last_run: AuditRunView | None


class AuditList(BaseModel):
    enabled: bool = Field(description="The switch for audit runs (Studio spend).")
    audits: list[AuditRow]


class FindingRow(BaseModel):
    id: uuid.UUID
    title: str
    detail: str | None
    channel: str | None
    severity: str
    status: Literal["open", "fixed", "dismissed"]
    flagged: bool
    task_id: uuid.UUID | None
    asset_ref: str | None = None
    screenshot_url: str | None = None
    issue: str | None = None  # the claims audit's words: what is wrong, what the page said, whose number, the wording to use
    excerpt: str | None = None
    customer: str | None = None
    approved_alternative: str | None = None
    seen: str | None = None  # verified_visible | in_html_only | not_found | not_checked: what the live page says about the quoted text
    seen_label: str | None = None  # the same in plain words
    first_seen_at: UtcDatetime
    last_seen_at: UtcDatetime


class AuditSwitch(BaseModel):
    enabled: bool


class AuditEdit(BaseModel):
    agent_id: str | None = Field(None, max_length=64, description="The Studio agent that runs this audit; empty clears it.")
    mode: str | None = Field(None, max_length=60)
    channel: str | None = Field(None, max_length=200, description="The channel a finding is filed under when it names none; empty clears it.")
    enabled: bool | None = Field(None, description="Switch this one audit on or off.")
    schedule: Literal["manual", "daily", "weekly", "monthly", "before_event", "before_publish", "after_posted", "after_import", "after_event", "after_deploy"] | None = None
    schedule_day: int | None = Field(None, ge=0, le=6)
    watch: str | None = Field(None, max_length=4000, description="Community scout: what to watch, one subreddit, forum, channel or keyword per line; empty clears it.")
    owner_id: str | None = Field(None, description="The person its findings go to first; empty clears it. Must be an active Marketing user.")


class RunAllItem(BaseModel):
    key: str
    started: bool
    status: str | None
    reason: str | None


class RunAllResult(BaseModel):
    items: list[RunAllItem]
    started: int
    skipped: int


class AssuranceRow(BaseModel):
    key: str
    name: str
    slot: str | None
    schedule: str
    owner_name: str | None
    last_run_at: UtcDatetime | None
    last_status: Literal["running", "succeeded", "failed"] | None
    runs_this_week: int
    failed_in_a_row: int
    late: bool = Field(description="A scheduled audit with no run since its period began, past the one-day grace.")
    new: int = Field(description="Findings first seen this week.")
    fixed: int = Field(description="Findings closed this week because a later run no longer showed them.")
    open: int = Field(description="Still open at the end of the week.")
    high: int
    medium: int
    low: int
    trend: int = Field(description="Open now minus open at the start of the week: negative is better.")


class AssuranceReport(BaseModel):
    week_start: date
    rows: list[AssuranceRow]
