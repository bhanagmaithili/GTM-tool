"""Workflows (Phase 1, T1): what the Channels page and a channel's setup page read and write. Names start with Workflow so they stay unique in the OpenAPI document."""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef


class WorkflowOption(BaseModel):
    value: str
    label: str
    disabled: bool = Field(False, description="Shown greyed and refused: it needs something that is not built yet.")


class WorkflowField(BaseModel):
    key: str
    label: str
    kind: str = Field(description="dropdown, multi, onoff, text, number, date, person or people.")
    options: list[WorkflowOption] = Field(default_factory=list)
    default: Any = None
    required: bool = False
    note: str = ""
    when: str | None = Field(None, description="Shown only when this other field of the section has one of when_in.")
    when_in: list[str] = Field(default_factory=list)


class WorkflowSection(BaseModel):
    name: str
    fields: list[WorkflowField] = Field(default_factory=list)
    values: dict[str, Any] = Field(default_factory=dict, description="What is saved now (a person is an id, tick boxes a list).")
    editable: bool = Field(description="False for a type whose module is not built: the section is shown read-only.")
    note: str | None = None


class WorkflowStep(BaseModel):
    name: str
    on: bool = True
    kind: str | None = None
    who: str | None = None
    person: str | None = None
    agent: str | None = None
    starts: str | None = None
    due: str | None = None
    send_back_to: int | None = None
    rounds: str | None = None
    resubmitted: str | None = None
    comment_required: bool | None = None
    tell: list[str] | None = None


class WorkflowChannelRow(BaseModel):
    id: uuid.UUID
    name: str
    category: str | None = Field(description="Worked out by rule from the channel list, never stored.")
    type_key: str | None
    type_label: str | None
    motion_key: str
    motion_name: str
    feeds: list[str] = Field(description="The motions it feeds, worked out from the primary motion.")
    status: str = Field(description="active, paused, draft or parked: the channel's one stored state, read in four words.")
    status_label: str
    status_reason: str | None
    owner: PersonRef | None
    approver: PersonRef | None
    new_flow: bool
    editable: bool = Field(description="True for the piece-based types, whose full setup Phase 1 builds.")
    setup_started: bool
    missing: int = Field(description="Required fields still empty.")
    target_label: str | None
    fit: str | None


class WorkflowChannelList(BaseModel):
    channels: list[WorkflowChannelRow]
    categories: list[str]
    statuses: list[WorkflowOption]


class WorkflowTypeInfo(BaseModel):
    key: str
    label: str
    unit: str
    sections: list[str]
    steps: list[str]
    editable: bool
    channels: int = Field(description="How many of the 52 channels have this type.")


class WorkflowChannelDetail(BaseModel):
    channel: WorkflowChannelRow
    type: WorkflowTypeInfo | None
    sections: list[WorkflowSection]
    steps: list[WorkflowStep]
    steps_are_default: bool = Field(description="True while the list is the type's default; saving a change makes it this channel's own.")
    steps_note: str
    missing_required: list[str]
    people: list[PersonRef]
    statuses: list[WorkflowOption]


class WorkflowSetupBody(BaseModel):
    """What the setup page saves. Every part is optional: only what is sent changes. Sections map a section name to the fields sent for it."""
    status: str | None = Field(None, description="active, paused, draft or parked.")
    status_reason: str | None = Field(None, description="Why, when parking.")
    owner_user_id: uuid.UUID | None = None
    sections: dict[str, dict[str, Any]] = Field(default_factory=dict)
    steps: list[dict[str, Any]] | None = None


class WorkflowNewFlowBody(BaseModel):
    on: bool
