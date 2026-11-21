"""The Sequences page rows: one per sequence, with the state, the plain sentence and where Take action opens. Read only."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef

RowState = Literal["late", "due_soon", "waiting", "on_track", "paused", "awaiting_approval", "draft"]
RowGroup = Literal["needs_person", "on_track", "hidden"]


class StepStrip(BaseModel):
    position: int
    label: str
    who: str | None = None
    state: Literal["done", "current", "todo"]


class ApprovalLine(BaseModel):
    people: list[str] = Field(default_factory=list, description="The chain in order, read from Approval settings for this kind of piece (the sequence's own approver only when the kind has no chain).")
    source: Literal["approval_settings", "sequence", "none"]
    note: str | None = Field(None, description="For example 'client sign-off: not named yet'.")


class RowAction(BaseModel):
    """Where Take action opens: a task in My day (?task=) or a piece in Review & send (?piece=&focus=). Never a list."""

    target: Literal["task", "piece"]
    task_id: uuid.UUID | None = None
    piece_id: uuid.UUID | None = None
    focus: str | None = Field(None, description="The control to scroll to and highlight: research-notes, approve, publish, final-file, edit, send-for-review.")


class SequencePageRow(BaseModel):
    id: uuid.UUID
    name: str
    channel: str | None = None
    piece_kind: str
    state: RowState
    group: RowGroup
    headline: str = Field(description="The first words, coloured by state: '3 days late.', 'Due 23 Nov.', 'In review 2 days.', 'On track.', 'Paused.'")
    sentence: str
    owner: PersonRef | None = None
    who: PersonRef | None = Field(None, description="The person who has the next step.")
    run_id: uuid.UUID | None = None  # the period's run (Phase 1 track H: its own steps are read and changed by run)
    period_start: date | None = None
    how_often: str | None = Field(None, description="Read from the channel's target (or the sequence's own rhythm when the channel has none).")
    how_often_from_channel: bool = False
    channel_id: uuid.UUID | None = None
    next_piece: date | None = None
    approvals: ApprovalLine
    step_position: int = 0
    step_total: int = 0
    step_label: str | None = None
    steps: list[StepStrip] = Field(default_factory=list)
    due_on: date | None = None
    days_late: int = 0
    piece_id: uuid.UUID | None = None
    action: RowAction | None = None
    can_take_action: bool = False
    can_edit: bool = False
    is_test: bool = False
    channel_note: str | None = Field(None, description="Said when this sequence is on track but its channel has overdue tasks that are not steps of this sequence: the Control panel counts them against the channel, so the two screens say why they differ.")


class SequencePageRows(BaseModel):
    rows: list[SequencePageRow]
    late: int
    waiting: int
    on_track: int
    hidden: int = Field(description="Draft and test sequences left out of the list.")
