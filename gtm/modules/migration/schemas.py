from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class JobView(BaseModel):
    key: str
    phase: str | None = Field(default=None, description="M2b only: list, check or import.")
    label: str
    what: str
    needs: list[str]
    studio: bool
    status: str
    counts: dict[str, Any]
    report: dict[str, Any]
    credits: dict[str, Any]
    stop_reason: str | None
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None
    can_stop: bool
    can_resume: bool


class BatchView(BaseModel):
    id: uuid.UUID
    job_key: str
    label: str
    status: str
    counts: dict[str, Any]
    changes: int
    by: PersonRef | None
    created_at: UtcDatetime
    undone_at: UtcDatetime | None


class RepSheets(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    sheets: int
    last_at: UtcDatetime | None
    heyreach_sender_id: str | None


class DoneCheckView(BaseModel):
    key: str
    label: str
    ok: bool
    detail: str


class UnmatchedView(BaseModel):
    id: uuid.UUID
    file_name: str | None
    tab: str | None
    row_number: int | None
    rep_name: str | None
    who: str
    company: str
    reason: str | None


class FailedAccount(BaseModel):
    company_id: uuid.UUID
    company: str
    error: str | None
    tries: int


class WaitingDomain(BaseModel):
    company_id: uuid.UUID
    company: str
    domain: str
    reason: str | None


class StartButton(BaseModel):
    """One of the three that spend credits (spec 31.16). Rakesh only."""

    key: str
    label: str
    job: str
    started_at: UtcDatetime | None
    can_click: bool
    why_not: str | None


class RepEstimate(BaseModel):
    name: str
    skip: int = 0
    fill: int = 0
    new: int = 0
    moltsets_records: int = 0
    moltsets_phone_tokens: int = 0
    exa_searches: int = 0


class AccountSpend(BaseModel):
    company_id: uuid.UUID
    company: str
    owner: str
    mode: str
    moltsets_records: int
    moltsets_phone_tokens: int
    exa_searches: int


class ProspectingEstimate(BaseModel):
    """What Rakesh reads before Start prospecting (spec 31.16). The spend is a ceiling, from the per-account guards in 31.10, for what's still to go."""

    eligible: int
    skip: int
    fill: int
    new: int
    waiting_for_sheet: int
    moltsets_records: int
    moltsets_phone_tokens: int
    moltsets_tokens_left: int | None = None
    exa_searches: int
    hours_at_records_budget: float | None
    days_at_exa_budget: float | None
    by_rep: list[RepEstimate]
    largest: list[AccountSpend]


class ExistingFolder(BaseModel):
    link: str = Field(min_length=1, max_length=2000)


class ExistingFileChoice(BaseModel):
    rep_id: uuid.UUID | None = None
    tabs: dict[str, dict[str, str | None]] = Field(default_factory=dict, description="Each tab to import, with what each of its columns holds.")
    roles: dict[str, str] = Field(default_factory=dict, description="A tab's job, if it isn't a plain import: fill or tracking.")


class ExistingImport(BaseModel):
    files: dict[str, ExistingFileChoice]


class MigrationOverview(BaseModel):
    jobs: list[JobView]
    done_means: list[DoneCheckView]
    heyreach_key_set: bool
    failed_accounts: list[FailedAccount]
    waiting_domains: list[WaitingDomain]
    budgets: dict[str, int]
    batches: list[BatchView]
    reps: list[RepSheets]
    unmatched: list[UnmatchedView]
    unmatched_total: int
    sheets_in_at: UtcDatetime | None
    first_pass_over: bool
    snapshot_confirmed_at: UtcDatetime | None
    snapshot_confirmed_by: PersonRef | None
    snapshot_note: str | None
    starts: list[StartButton]
    estimate: ProspectingEstimate
    existing_folder_link: str | None
    existing_fields: list[str]
    merge_stop_percent: int
    merge_stop_group: int
    merge_stop_cross_domain: bool
    drafts_per_rep_per_day: int


class SnapshotConfirm(BaseModel):
    note: str = Field(min_length=3, max_length=500, description="Where the snapshot is, so someone can find it if it's needed.")


class MigrationSettingsChange(BaseModel):
    merge_stop_percent: int | None = Field(None, ge=1, le=100)
    merge_stop_group: int | None = Field(None, ge=2, le=1000)
    merge_stop_cross_domain: bool | None = None
    drafts_per_rep_per_day: int | None = Field(None, ge=1, le=500)
    budgets: dict[str, int] | None = None


class ColumnView(BaseModel):
    header: str
    field: str | None
    example: str | None


class TabPreview(BaseModel):
    name: str
    rows: int
    columns: list[ColumnView]


class SheetPreview(BaseModel):
    file_name: str
    fields: list[str]
    tabs: list[TabPreview]


class SheetResult(BaseModel):
    rows: int
    created: int
    matched: int
    filled: int
    unmatched: int
    notes: int
    conflicts: int
    different_company: int


class MapRow(BaseModel):
    company_id: uuid.UUID


class AssignAgencyAccount(BaseModel):
    owner_id: uuid.UUID


class RevisitAgencyAccount(BaseModel):
    on: date


class LinkedInSetup(BaseModel):
    api_key: str | None = Field(None, description="Sent once, sealed, and never returned.")
    senders: dict[uuid.UUID, str] = Field(default_factory=dict, description="Each rep's HeyReach sender ID. Blank removes it.")
