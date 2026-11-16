from __future__ import annotations

import uuid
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
    first_seen_at: UtcDatetime
    last_seen_at: UtcDatetime


class AuditSwitch(BaseModel):
    enabled: bool


class AuditEdit(BaseModel):
    agent_id: str | None = Field(None, max_length=64, description="The Studio agent that runs this audit; empty clears it.")
    mode: str | None = Field(None, max_length=60)
    channel: str | None = Field(None, max_length=200, description="The channel a finding is filed under when it names none; empty clears it.")
    enabled: bool | None = Field(None, description="Switch this one audit on or off.")


class RunAllItem(BaseModel):
    key: str
    started: bool
    status: str | None
    reason: str | None


class RunAllResult(BaseModel):
    items: list[RunAllItem]
    started: int
    skipped: int
