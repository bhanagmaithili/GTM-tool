from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class DraftContact(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    email_sendable: bool
    phone: str | None
    linkedin_url: str | None
    timezone: str | None
    buying_role: str | None
    why_this_person: str | None


class DraftAccount(BaseModel):
    id: uuid.UUID
    name: str
    domain: str | None


class DraftCard(BaseModel):
    id: uuid.UUID
    channel: str
    channel_label: str
    step_index: int | None = Field(description="None for a signal touch, which sits outside the schedule.")
    step_total: int
    goal: str | None
    sequence_name: str
    status: str
    thread: str | None = Field(description="new or reply, for an email.")
    subject: str | None
    body: str | None
    ps_line: str | None
    edited: bool
    updated_with_signal: bool
    drafting: bool = Field(description="Studio is writing it now.")
    error: str | None
    opened: bool
    due_at: UtcDatetime | None
    approved_at: UtcDatetime | None
    scheduled_for: UtcDatetime | None
    sent_at: UtcDatetime | None
    hold_reason: str | None
    task_id: uuid.UUID | None = Field(description="A call step's task, for the call screen to complete.")
    contact: DraftContact
    account: DraftAccount | None


class DraftDetail(BaseModel):
    """What went into a draft, for whoever's reading it."""

    card: DraftCard
    signals: list[dict[str, Any]]
    touches: list[dict[str, Any]]
    inputs: dict[str, Any] | None


class TemplateOption(BaseModel):
    id: uuid.UUID
    name: str


class StageOption(BaseModel):
    id: str
    label: str


class StartContact(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    buying_role: str | None
    ticked: bool = Field(description="An economic buyer or champion who can join.")
    ok: bool
    reason: str | None = Field(description="Why they can't join.")
    note: str | None


class CampaignStart(BaseModel):
    task_id: uuid.UUID
    company_id: uuid.UUID
    company_name: str
    contacts: list[StartContact]
    template: TemplateOption | None
    templates: list[TemplateOption]


class FinishedCampaign(BaseModel):
    task_id: uuid.UUID
    contact_id: uuid.UUID
    contact_name: str
    company_name: str | None


class ReviewPage(BaseModel):
    rep: PersonRef
    can_choose_rep: bool
    starts: list[CampaignStart]
    finished: list[FinishedCampaign]
    replies: list[DraftCard]
    due_today: list[DraftCard]
    overdue: list[DraftCard]
    approved: list[DraftCard]
    upcoming: list[DraftCard]
    sent_today: list[DraftCard]
    waiting_for_room: int = Field(description="People waiting for room in this rep's day.")


class ReviewCount(BaseModel):
    count: int


class DraftEdit(BaseModel):
    subject: str | None = Field(None, max_length=500)
    body: str = Field(max_length=20000)


class RegenerateDraft(BaseModel):
    instruction: str | None = Field(None, max_length=1000)


class BulkApprove(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class BulkSkipped(BaseModel):
    id: uuid.UUID
    reason: str


class BulkResult(BaseModel):
    approved: int
    skipped: list[BulkSkipped]


class StartCampaign(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    sequence_id: uuid.UUID | None = None


class StartResult(BaseModel):
    enrolled: int
    queued: int
    skipped: list[str]


class FinishedChoice(BaseModel):
    choice: Literal["nurture", "close"]


class OutreachSettings(BaseModel):
    domains: list[str] = Field(default_factory=list, max_length=50)
    default_sequence_id: uuid.UUID | None = None
    ps_line: str = Field(max_length=500)
    window_start: str
    window_end: str
    inbox_cap: int = Field(ge=1, le=200)
    ramp_week_1: int = Field(ge=1, le=200)
    ramp_week_2: int = Field(ge=1, le=200)
    bounce_pause_rate: float = Field(gt=0, le=1)
    new_per_day: int | None = Field(None, ge=0, le=500, description="The most new people a rep starts in a day. Empty: whatever their inboxes can carry.")
    late_stages: list[str] = Field(default_factory=list, description="Someone whose account has an open deal in one of these can't join a campaign.")


class OutreachSettingsView(OutreachSettings):
    can_edit: bool
    templates: list[TemplateOption]
    stages: list[StageOption]

