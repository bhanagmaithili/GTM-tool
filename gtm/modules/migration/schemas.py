from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from gtm.modules.sourcing.queue_schemas import ReturnTag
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
    evidence_url: str | None = None
    note: str | None = None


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
    enrich: int = 0
    moltsets_records: int = 0
    moltsets_phone_tokens: int = 0
    exa_searches: int = 0
    fullenrich_credits: int = 0


class AccountSpend(BaseModel):
    company_id: uuid.UUID
    company: str
    owner: str
    mode: str
    moltsets_records: int
    moltsets_phone_tokens: int
    exa_searches: int
    fullenrich_credits: int


class EstimateSide(BaseModel):
    """Part 1 or the held accounts. Accounts and gaps are all of them, and the spend is a ceiling for what's still to go."""

    accounts: int = 0
    new: int = 0
    fill: int = 0
    enrich: int = 0
    skip: int = 0
    contacts_with_gaps: int = 0
    missing_emails: int = 0
    missing_phones: int = 0
    missing_linkedin: int = 0
    directors_missing_phone: int = 0
    moltsets_records: int = 0
    moltsets_phone_tokens: int = 0
    exa_searches: int = 0
    fullenrich_credits: int = 0
    hours_at_records_budget: float | None = None
    days_at_exa_budget: float | None = None
    by_rep: list[RepEstimate] = Field(default_factory=list)
    largest: list[AccountSpend] = Field(default_factory=list)


class ProspectingEstimate(BaseModel):
    """What Rakesh reads before Start prospecting and Release held accounts (spec 31.16, 31.17). The spend is a ceiling, from the per-account guards in 31.10."""

    part_1: EstimateSide
    held: EstimateSide
    older_review: EstimateSide = Field(description="Older accounts waiting for Annie, separate from the run. The spend is what they'd use if she approved them all (spec 31.18).")
    left_out: dict[str, int] = Field(description="Accounts M5 left out, by reason.")
    moltsets_tokens_left: int | None = Field(default=None, description="The last count Studio reported, if it has.")
    tokens_warning: str | None = None
    export_31_oct: dict[str, dict[str, int]] = Field(description="The spec's sanity-check numbers, to compare with after M2b (spec 31.17).")


class HeldAccount(BaseModel):
    company_id: uuid.UUID
    company: str
    owner: str
    mode: str
    status: str


class StartRun(BaseModel):
    held_user_ids: list[uuid.UUID] = Field(default_factory=list, description="Prospecting only: people whose accounts wait for Part 2.")


class ExistingFolder(BaseModel):
    link: str = Field(min_length=1, max_length=2000)


class ExistingFileChoice(BaseModel):
    rep_id: uuid.UUID | None = None
    tabs: dict[str, dict[str, str | None]] = Field(default_factory=dict, description="Each tab to import, with what each of its columns holds.")
    roles: dict[str, str] = Field(default_factory=dict, description="A tab's job, if it isn't a plain import: fill or tracking.")


class ExistingImport(BaseModel):
    files: dict[str, ExistingFileChoice]
    listing: str | None = Field(default=None, description="Which reading of the folder these choices came from, from the job's report.")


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
    last_tick_at: UtcDatetime | None = Field(description="When a worker last ran the jobs, so the page can say if none has for a while.")
    snapshot_confirmed_at: UtcDatetime | None
    snapshot_confirmed_by: PersonRef | None
    snapshot_note: str | None
    starts: list[StartButton]
    estimate: ProspectingEstimate
    hold_choices: list[PersonRef] = Field(description="Everyone who owns an eligible account, for the hold list.")
    held_users: list[PersonRef] = Field(description="Who was chosen at Start prospecting.")
    release_held: StartButton | None = Field(description="Only there while at least one account is held.")
    held_accounts: list[HeldAccount]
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


class RevisitAgencyAccount(BaseModel):
    on: date


class OlderDeal(BaseModel):
    name: str
    stage: str


class OlderAccount(BaseModel):
    """One row in Annie's "Older accounts to review" (spec 31.18)."""

    company_id: uuid.UUID
    company: str
    domain: str
    ae: str | None = None
    sdr: str | None = None
    recent_date: date | None = None
    status: str
    revisit_on: date | None = None
    mode: str
    contacts: int
    missing_emails: int
    missing_phones: int
    missing_linkedin: int
    last_activity_at: UtcDatetime | None = None
    deals: list[OlderDeal] = Field(default_factory=list)
    intent_score: int | None = None
    intent_checked_at: UtcDatetime | None = None
    high_intent: bool = False
    intent_title: str | None = None
    signals: list[str] = Field(default_factory=list)
    requalify: ReturnTag | None = Field(default=None, description="Re-qualified on today's criteria (sourcing/returning.py): being checked, or its verdict.")
    note: str | None = Field(default=None, description='Why it is here, when it came another way: "Owned by Agency; assign an AE and SDR".')


class OlderAccounts(BaseModel):
    items: list[OlderAccount]


class ApproveOlderAccounts(BaseModel):
    company_ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)


class OlderAccountsApproved(BaseModel):
    approved: int
    nothing_to_do: int = Field(description="Approved, but with nothing to look up, so nothing runs.")


class LinkedInSetup(BaseModel):
    api_key: str | None = Field(None, description="Sent once, sealed, and never returned.")
    senders: dict[uuid.UUID, str] = Field(default_factory=dict, description="Each rep's HeyReach sender ID. Blank removes it.")
