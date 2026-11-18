from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.content.schemas import Kind as PieceKind
from gtm.platform.schemas import PersonRef

ContentRhythm = Literal["weekly", "monthly", "custom"]
ContentSeqStatus = Literal["draft", "awaiting_approval", "approved", "paused"]
ContentStepKind = Literal["theme_request", "agent", "review", "approve", "publish", "share_kit", "measure"]
ContentStepAgent = Literal["pipeline", "sequence_run"]
ApproverRole = Literal["product", "client", "named_answerer"]  # the roles an admin names a person for in Review and send > Approval settings


class ContentStepIn(BaseModel):
    kind: ContentStepKind
    label: str | None = Field(None, max_length=200)
    user_id: uuid.UUID | None = Field(None, description="Who does it; the sequence's owner when left out.")
    offset_days: int = Field(0, ge=0, le=365, description="Days after the period starts.")
    channel: str | None = Field(None, max_length=120, description="This step's own channel, one of the sequence's program's channels; the sequence's channel when left out.")
    approver_id: uuid.UUID | None = Field(None, description="An Approve step only: who approves it; the sequence's approver when left out.")
    agent: ContentStepAgent | None = Field(None, description="A Draft step only: who drafts it in Studio (pipeline = the Marketing Content Pipeline, sequence_run = the content sequence agent). Empty: a person drafts it. Runs only while an admin has agent drafting on.")


class ContentStep(ContentStepIn):
    id: uuid.UUID
    position: int
    user: PersonRef | None = None
    approver: PersonRef | None = None


class ContentRunItem(BaseModel):
    id: uuid.UUID
    period_start: date
    theme: str | None = None
    notes: str | None = None
    references: str | None = None
    piece_id: uuid.UUID | None = None
    piece_status: str | None = None
    open_steps: int = 0
    agent_state: str | None = Field(None, description="What the agent step is at: waiting, queued, drafted, failed, package_queued, packaged, package_failed. Empty when a person drafts it.")
    agent_message: str | None = Field(None, description="What the agent is doing, or why it didn't, in plain words.")
    agent_piece_ids: list[uuid.UUID] = Field(default_factory=list, description="Every piece the agent made for this period (all wait in Review and send).")
    created_at: datetime


class ContentRunChange(BaseModel):
    theme: str | None = Field(None, max_length=2000)
    notes: str | None = Field(None, max_length=5000)
    references: str | None = Field(None, max_length=5000)


class ContentSequenceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    channel: str | None = None
    program: str | None = None
    piece_kind: PieceKind = "post"
    theme_request: str | None = Field(None, max_length=2000, description="What the run's first (theme) task asks for, in your words. The standard wording when left out.")
    persona: str | None = Field(None, max_length=300, description="Who the content is for, in your words. The Brief agent's usual audience when left out.")
    motion: str | None = Field(None, max_length=120, description="The marketing motion letter A to E and the audience, e.g. 'B - SI partner leads'. 'unknown' goes to the Brief agent when left out.")
    rhythm: ContentRhythm = "weekly"
    interval_days: int | None = Field(None, ge=1, le=366, description="Custom rhythm: days between periods.")
    start_date: date
    owner_id: uuid.UUID | None = Field(None, description="You, when left out.")
    approver_id: uuid.UUID | None = None
    approver_role: ApproverRole | None = Field(None, description="Instead of a person: whoever holds this role when it is sent for approval.")
    second_approver_id: uuid.UUID | None = Field(None, description="Optional second approval, after the first.")
    second_approver_role: ApproverRole | None = None


class ContentSequenceChange(BaseModel):
    """Only the fields sent change. Changing an approved sequence puts it back to awaiting approval."""

    name: str | None = Field(None, min_length=1, max_length=200)
    channel: str | None = None
    program: str | None = None
    piece_kind: PieceKind | None = None
    theme_request: str | None = Field(None, max_length=2000)
    persona: str | None = Field(None, max_length=300)
    motion: str | None = Field(None, max_length=120)
    rhythm: ContentRhythm | None = None
    interval_days: int | None = Field(None, ge=1, le=366)
    start_date: date | None = None
    owner_id: uuid.UUID | None = None
    approver_id: uuid.UUID | None = None
    approver_role: ApproverRole | None = None
    second_approver_id: uuid.UUID | None = None
    second_approver_role: ApproverRole | None = None


class ContentSequenceItem(BaseModel):
    id: uuid.UUID
    name: str
    channel: str | None
    program: str | None
    piece_kind: str
    theme_request: str | None = None
    persona: str | None = None
    motion: str | None = None
    rhythm: str
    interval_days: int | None
    start_date: date
    status: ContentSeqStatus
    owner: PersonRef | None
    approver: PersonRef | None
    approver_role: ApproverRole | None = None
    second_approver: PersonRef | None = None
    second_approver_role: ApproverRole | None = None
    approval_stage: int = Field(0, description="0: waiting for the approver. 1: the approver is done and the second approver is next.")
    approved_at: datetime | None
    steps: int
    next_due: date | None = Field(None, description="The start of the next period, for an approved sequence.")
    last_run: date | None = None
    can_edit: bool
    can_submit: bool
    can_approve: bool
    rhythm_from_channel: bool = Field(False, description="True while the channel has a Target output: the period comes from it, and this sequence's own Repeats is not used.")
    channel_id: uuid.UUID | None = Field(None, description="The Control panel channel this sequence works for, when its program and channel name match one.")
    channel_target: str | None = Field(None, description="That channel's Target output in words (1 per fortnight, Once); empty while not set.")
    channel_target_count: int | None = None
    channel_target_per: str | None = None
    target_can_edit: bool = Field(False, description="Whether you may set the channel's target: its owner, Raghav and admins.")


class ContentSequenceDetail(ContentSequenceItem):
    step_list: list[ContentStep]
    runs: list[ContentRunItem]


class ContentSequenceNote(BaseModel):
    note: str | None = Field(None, max_length=2000)


class ContentSequenceApprove(BaseModel):
    """Optional: the motion and persona the approver sets as they approve (the approver may not edit the sequence). A sequence whose Draft step has an agent can't be approved without both."""

    motion: str | None = Field(None, max_length=120, description="The sales motion, written with its M-number: 'M3 SI partners'.")
    persona: str | None = Field(None, max_length=300, description="Who the content is for, in your words.")


class ContentSequenceSettings(BaseModel):
    runner_on: bool = Field(description="Whether the daily runner makes runs and tasks for approved sequences. Off until an admin turns it on.")
    author_reviews_on: bool = Field(False, description="Pillar pages: when on, an agent's draft of a page lands with its author (a draft, theirs) to edit or replace, and goes on to the approval steps only when they Send for review. Off: it goes straight to the approver.")
    comparison_competitor_on: bool = Field(False, description="Comparison pages: when on, a comparison page can't be sent for review until its competitor is named. Off: it is sent as before.")
    readable_drafts_on: bool = Field(False, description="Pages, articles and comparison pages open on a Preview with an Edit tab in Review & send. Off: the draft is the plain text box it always was.")
    agent_on: bool = Field(False, description="Whether Draft steps that name an agent are drafted by Studio. Off until an admin turns it on: every draft spends tokens.")
    agent_ready: bool = Field(False, description="Whether both Studio slots (marketing.content_pipeline, marketing.content_sequence_run) are on in Settings.")


class ContentSequenceSettingsChange(BaseModel):
    runner_on: bool | None = None
    agent_on: bool | None = None
    author_reviews_on: bool | None = None
    comparison_competitor_on: bool | None = None
    readable_drafts_on: bool | None = None


class ContentRunProgress(BaseModel):
    """One period still in progress: which step it is at, whether that step has passed its day, and where its draft piece is."""

    run_id: uuid.UUID
    sequence_id: uuid.UUID
    sequence_name: str
    program: str | None = None
    channel: str | None = None
    period_start: date
    step_position: int = Field(description="The step the run is at (1 = the first).")
    step_total: int
    step_kind: str
    step_label: str | None = None
    due_on: date | None = Field(None, description="The day that step is due.")
    overdue: bool = Field(description="The step's day has passed and it is still open.")
    days_late: int = 0
    owner: PersonRef | None = None
    piece_id: uuid.UUID | None = None
    piece_status: str | None = None
    agent_state: str | None = None
    agent_message: str | None = None


class ContentChannelLoad(BaseModel):
    """What the approved sequences ask of one channel: tasks due today or earlier, how many of them are late, and the runs they belong to."""

    program: str | None = None
    channel: str | None = None
    sequences: int
    due_items: int
    overdue_items: int
    runs_in_progress: int
