"""What Settings → Events and the Account page's Events panel exchange."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

EventType = Literal["tradeshow", "roundtable", "webinar"]
EventStatus = Literal["Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"]
Role = Literal["sponsor", "exhibitor", "speaker", "attendee_company", "partner"]


class EventContact(BaseModel):
    name: str
    title: str | None = None
    linkedin_url: str | None = None


class Participant(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    domain: str | None = None
    deal_id: uuid.UUID | None = None
    edition_year: int
    role: str
    event_date: str | None = None
    source_url: str | None = None
    matched_on: str | None = None
    matched_text: str | None = None
    confirmed: bool
    segment: str | None = Field(default=None, description="Its segment if it's on the watchlist.")
    owner: PersonRef | None = None
    contacts: list[EventContact] = []


class AccountEvent(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    event: str
    edition_year: int
    role: str
    event_date: str | None = None
    location: str | None = None
    source_url: str | None = None
    confirmed: bool
    beacon_attending: bool
    upcoming: bool


class EventRow(BaseModel):
    id: uuid.UUID
    name: str
    website: str | None = None
    location: str | None = None
    date_start: date | None = None
    date_end: date | None = None
    edition_year: int | None = None
    beacon_attending: bool
    beacon_people: list[PersonRef] = []
    notes: str | None = None
    last_swept_at: UtcDatetime | None = None
    last_run_status: str | None = None
    last_run_error: str | None = None
    sweeping: bool = False
    confirmed_count: int = 0
    unconfirmed_count: int = 0
    type: str = "tradeshow"
    status: str = "Proposed"
    organiser: str | None = None
    format: str | None = None
    city: str | None = None
    booth_options: list[Any] | None = None
    expected_cost_cents: int | None = None
    currency: str = "USD"
    owner: PersonRef | None = None
    progress_done: int = 0
    progress_total: int = 0


class EventsOverview(BaseModel):
    can_edit: bool
    weekly_enabled: bool
    schedule_allowed: bool = Field(description="False where scheduled runs don't fire, as on staging.")
    slot_ready: bool = Field(description="Whether the events.participation slot is on and has a webhook.")
    connected: bool
    items: list[EventRow]


class EventSettingsChange(BaseModel):
    weekly_enabled: bool


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=200)
    date_start: date | None = None
    date_end: date | None = None
    edition_year: int | None = Field(default=None, ge=2000, le=2100)
    beacon_attending: bool = False
    beacon_people: list[uuid.UUID] = []
    notes: str | None = Field(default=None, max_length=5000)
    type: EventType = "tradeshow"
    organiser: str | None = Field(default=None, max_length=200)
    format: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=200)
    booth_options: list[Any] | None = None
    expected_cost_cents: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    owner_id: uuid.UUID | None = None


class EventChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    location: str | None = Field(default=None, max_length=200)
    date_start: date | None = None
    date_end: date | None = None
    edition_year: int | None = Field(default=None, ge=2000, le=2100)
    beacon_attending: bool | None = None
    beacon_people: list[uuid.UUID] | None = None
    notes: str | None = Field(default=None, max_length=5000)
    type: EventType | None = None
    organiser: str | None = Field(default=None, max_length=200)
    format: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=200)
    booth_options: list[Any] | None = None
    expected_cost_cents: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    owner_id: uuid.UUID | None = None


class SweepStarted(BaseModel):
    run_id: uuid.UUID


# ---- Event foundation (P1): the event page, stages, approvals, documents, checklist, payables, status ----


class ApprovalStepIn(BaseModel):
    user_id: uuid.UUID | None = None
    role: str | None = None


class CostLimit(BaseModel):
    """The most Beacon will pay per meeting an event is expected to book; the fit check's cost gate compares against it. No amount means not set."""

    amount: Decimal | None = Field(default=None, description="Per meeting, in the currency below; empty clears the limit.")
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class EventConfig(BaseModel):
    approval_chain: dict[str, list[ApprovalStepIn]] = {}
    approval_mode: dict[str, Literal["sequence", "all"]] = {}
    tasks_enabled: bool = False
    # Emailing approvers about a request: one switch (off) and who is copied.
    approval_email_enabled: bool = False
    approval_email_cc: list[uuid.UUID] = []
    approval_email_reply_capture_enabled: bool = False
    # How an event lead can end (Events E3). "converted to deal" is always first and is set only by Convert to deal.
    lead_end_statuses: list[str] = ["converted to deal", "not interested", "no response", "closed"]
    cost_per_meeting_limit: CostLimit = CostLimit()


class EventConfigChange(BaseModel):
    approval_chain: dict[str, list[ApprovalStepIn]] | None = None
    approval_mode: dict[str, Literal["sequence", "all"]] | None = None
    tasks_enabled: bool | None = None
    approval_email_enabled: bool | None = None
    approval_email_cc: list[uuid.UUID] | None = None
    approval_email_reply_capture_enabled: bool | None = None
    lead_end_statuses: list[str] | None = None
    cost_per_meeting_limit: CostLimit | None = None  # not sent = unchanged; an empty amount clears it


class StatusMove(BaseModel):
    to_status: EventStatus
    reason: str | None = Field(default=None, max_length=2000)


class EventStatusChange(BaseModel):
    id: uuid.UUID
    from_status: str | None = None
    to_status: str
    changed_by: PersonRef | None = None
    changed_at: UtcDatetime
    reason: str | None = None


class DecisionView(BaseModel):
    step: int
    decision: str
    reason: str | None = None
    decided_by: PersonRef | None = None
    decided_at: UtcDatetime


class ApprovalView(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    kind: str
    status: str
    step: int
    steps: int
    mode: str = "sequence"
    waiting_on: list[PersonRef] = []
    amount_cents: int | None = None
    currency: str
    description: str | None = None
    note: str | None = None
    vendor: str | None = None
    outcome: str | None = None
    requested_by: PersonRef | None = None
    created_at: UtcDatetime
    decided_at: UtcDatetime | None = None
    can_decide: bool = False
    decisions: list[DecisionView] = []


class ApprovalAsk(BaseModel):
    kind: Literal["qualification", "commercial", "finance", "expense"]
    amount_cents: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    description: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=5000)
    vendor: str | None = Field(default=None, max_length=200)  # who is paid; empty means the event's organiser


class ApprovalDecide(BaseModel):
    decision: Literal["approve", "reject", "more_info", "go", "go_with_changes", "no_go"]
    reason: str | None = Field(default=None, max_length=5000)


class ApprovalComment(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class ApprovalAnswer(BaseModel):
    note: str = Field(min_length=1, max_length=5000)


class DocumentView(BaseModel):
    id: uuid.UUID
    kind: str
    filename: str
    url: str | None = None
    uploaded_by_name: str | None = None
    created_at: UtcDatetime
    archived: bool = False


class DocumentLink(BaseModel):
    kind: Literal["quote", "agreement", "insurance", "manual", "floorplan", "order"]
    filename: str = Field(min_length=1, max_length=500)
    url: str = Field(min_length=8, max_length=2000)
    drive_file_id: str | None = Field(default=None, max_length=200)
    content_type: str | None = Field(default=None, max_length=200)


class ItemHistoryView(BaseModel):
    id: uuid.UUID
    kind: str
    from_value: str | None = None
    to_value: str | None = None
    comment: str | None = None
    actor: PersonRef | None = None
    source: str | None = None
    at: UtcDatetime


class ChecklistItemView(BaseModel):
    id: uuid.UUID
    stage: str
    group: str | None = None
    label: str
    status: str
    required: bool
    owner: PersonRef | None = None
    due_date: date | None = None
    organiser_deadline: date | None = None
    overdue: bool = False
    owner_kind: Literal["marketing", "sales"] = "marketing"
    owner_function: str | None = None
    bucket: Literal["done", "overdue", "due", "not_ready"] = "due"
    done_by: PersonRef | None = None
    done_at: UtcDatetime | None = None
    history: list[ItemHistoryView] = []
    template_key: str | None = None


class ChecklistItemChange(BaseModel):
    comment: str | None = Field(default=None, max_length=5000)
    status: Literal["pending", "done", "covered_by_package", "to_buy", "to_ship", "not_needed"] | None = None
    owner_id: uuid.UUID | None = None
    due_date: date | None = None
    organiser_deadline: date | None = None
    label: str | None = Field(default=None, max_length=1000)
    owner_kind: Literal["marketing", "sales"] | None = None


class ItemComment(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class ChecklistItemNew(BaseModel):
    stage: EventStatus
    label: str = Field(min_length=1, max_length=1000)
    group: str | None = Field(default=None, max_length=100)
    required: bool = False
    owner_kind: Literal["marketing", "sales"] = "marketing"
    owner_id: uuid.UUID | None = None
    due_date: date | None = None


class PayableView(BaseModel):
    id: uuid.UUID
    amount_cents: int
    currency: str
    due_date: date | None = None
    agreement_doc_id: uuid.UUID | None = None
    external_ref: str | None = None
    status: str
    sent_at: UtcDatetime | None = None
    paid_at: UtcDatetime | None = None
    confirmation_ref: str | None = None


class EventTab(BaseModel):
    key: str
    label: str
    ready: bool = Field(description="False for a slot a later phase fills in.")


class Progress(BaseModel):
    done: int
    total: int
    percent: int


class EventProgress(BaseModel):
    overall: Progress
    by_stage: dict[str, Progress]
    by_area: dict[str, Progress]


class EventDetail(BaseModel):
    progress: EventProgress | None = None
    event: EventRow
    can_edit: bool
    stages: list[str]
    stage_labels: dict[str, str] = Field(default={}, description="The label to show for each stage on this event's type (the stage name is unchanged).")
    next_status: str | None = None
    confirm_blockers: list[str] = Field(default=[], description="What still stops Confirmed.")
    history: list[EventStatusChange] = []
    approvals: list[ApprovalView] = []
    documents: list[DocumentView] = []
    checklist: list[ChecklistItemView] = []
    tabs: list[EventTab] = []
    fit_summary: dict[str, Any] | None = Field(default=None, description="Placeholder until the fit score (a later phase) fills it in.")


class EventStageCount(BaseModel):
    done: int
    open: int
    overdue: int


class NextApproval(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    description: str | None = None
    amount_cents: int | None = None
    currency: str
    waiting_on: list[str] = []


class EventStatusSummary(BaseModel):
    event_id: uuid.UUID
    status: str
    as_of: date
    days_to_start: int | None = None
    stages: dict[str, EventStageCount]
    done: int
    open: int
    overdue: int
    next_approvals: list[NextApproval]


class MemberFunction(BaseModel):
    functions: list[Literal["events", "content", "seo_aeo", "demand_gen", "abm"]] = []
