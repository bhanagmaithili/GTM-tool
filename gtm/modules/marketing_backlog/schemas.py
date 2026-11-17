"""The backlog's API shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

Kind = Literal["content_topic", "ad_angle", "event", "outreach_play"]
Status = Literal["suggested", "accepted", "scheduled", "done", "rejected"]
Source = Literal["agent", "person"]


class BacklogEvidence(BaseModel):
    source: str | None = Field(None, max_length=60)
    ref: str | None = Field(None, max_length=500)
    excerpt: str | None = Field(None, max_length=600)


class BacklogItemFields(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    why_now: str | None = Field(None, max_length=2000)
    evidence: list[BacklogEvidence] = Field(default_factory=list, max_length=10)
    target_phrase: str | None = Field(None, max_length=300)
    audience: str | None = Field(None, max_length=300)
    angle: str | None = Field(None, max_length=300)
    suggested_format: str | None = Field(None, max_length=60)
    fact_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class BacklogItemCreate(BacklogItemFields):
    channel_id: uuid.UUID
    kind: Kind = "content_topic"


class BacklogItemChange(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=300)
    why_now: str | None = Field(None, max_length=2000)
    evidence: list[BacklogEvidence] | None = Field(None, max_length=10)
    target_phrase: str | None = Field(None, max_length=300)
    audience: str | None = Field(None, max_length=300)
    angle: str | None = Field(None, max_length=300)
    suggested_format: str | None = Field(None, max_length=60)
    fact_ids: list[uuid.UUID] | None = Field(None, max_length=20)


class Reject(BaseModel):
    reason: str = Field(min_length=3, max_length=1000, description="Why: kept so the same idea is not suggested again.")


class BacklogEvent(BaseModel):
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class BacklogItem(BaseModel):
    id: uuid.UUID
    channel_id: uuid.UUID
    channel_name: str
    kind: Kind
    title: str
    why_now: str | None
    evidence: list[BacklogEvidence]
    target_phrase: str | None
    audience: str | None
    angle: str | None
    suggested_format: str | None
    priority: int | None
    fact_ids: list[uuid.UUID]
    status: Status
    source: Source
    source_label: str = Field(description='"Agent suggestion" or "Added by <person>".')
    added_by: PersonRef | None
    reject_reason: str | None
    accepted_by: PersonRef | None
    accepted_at: datetime | None
    awaiting_approval: bool
    sequence_id: uuid.UUID | None
    run_id: uuid.UUID | None
    piece_id: uuid.UUID | None
    can_manage: bool = Field(description="True when the signed-in person may accept, edit, reject or add here: the channel's owner, a Marketing head or an admin.")
    can_approve: bool = Field(False, description="True when this idea waits for the approval step and the signed-in person is the one who approves it (or an admin).")
    created_at: datetime
    updated_at: datetime


class BacklogItemDetail(BacklogItem):
    events: list[BacklogEvent]


class Counters(BaseModel):
    suggested: int
    accepted: int
    scheduled: int
    done: int
    rejected: int
    ever_accepted: int = Field(description="Every item the owner ever accepted, whatever became of it.")
    ever_rejected: int
    accept_rate: float | None = Field(description="ever_accepted / (ever_accepted + ever_rejected) over decided suggestions; empty until one is decided.")


class NextRun(BaseModel):
    sequence_name: str
    needs_theme_by: date | None = Field(description="The period start of the run that takes the next idea.")
    takes_item_id: uuid.UUID | None = Field(description="The top idea of Up next, the one that feeds this run; empty when Up next is empty.")


class BacklogChannel(BaseModel):
    id: uuid.UUID
    name: str
    motion_name: str
    owner: PersonRef | None
    owner_note: str | None
    can_manage: bool
    counters: Counters
    parked: bool = Field(False, description="The channel is parked in the Marketing plan: the page hides it unless asked.")
    cadence: str | None = Field(None, description='How often it makes something, in words ("1 per week"); empty when none is set.')
    next_run: NextRun | None = Field(None, description="The approved content sequence of this channel and the run its next idea feeds; empty when it has none.")
    to_review: int = Field(0, description="Ideas waiting for the owner's decision (Suggested).")
    up_next: int = Field(0, description="Accepted ideas waiting for a run, in order.")
    is_mine: bool = Field(False, description="The signed-in person is this channel's owner (or holds its owner role); a head or admin who is not the owner is False.")
    running: bool = Field(False, description="The Marketing agent is already working on ideas for this channel.")


class SuggestStatus(BaseModel):
    ready: bool = Field(description="True when the Marketing agent's idea slot is on and can be asked.")
    message: str | None = Field(None, description="Why not, in plain words.")


class BacklogSuggestAsk(BaseModel):
    """'Suggest for my theme': an optional body on the suggest call. No body asks for 4 ideas on no theme."""

    theme: str | None = Field(None, max_length=300, description="Your own theme: every idea the agent returns must serve it.")
    count: int | None = Field(None, ge=3, le=5, description="How many ideas to ask for, 3 to 5 (default 4).")


class SuggestStarted(BaseModel):
    queued: bool
    message: str


class AcceptStep(BaseModel):
    on: bool = Field(description="When on, an owner accepting an Agent suggestion sends it to the approver instead; off by default.")
    approver: PersonRef | None
    role: str | None = Field(description="A role (product, client_step, named_answerer) instead of a person: whoever holds it approves.")
    role_label: str | None


class AcceptStepChange(BaseModel):
    on: bool
    approver_id: uuid.UUID | None = None
    role: str | None = None
