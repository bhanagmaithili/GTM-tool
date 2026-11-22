"""Workflows (Phase 1, T1): what the Channels page and a channel's setup page read and write. Names start with Workflow so they stay unique in the OpenAPI document."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef


class WorkflowOption(BaseModel):
    value: str
    label: str
    disabled: bool = Field(False, description="Shown greyed and refused: it needs something that is not built yet.")
    reason: str | None = Field(None, description="Why a greyed option is greyed (shown next to it); None when it is not greyed or has no field-specific reason.")


class WorkflowField(BaseModel):
    key: str
    label: str
    kind: str = Field(description="dropdown, multi, onoff, text, number, date, person or people.")
    options: list[WorkflowOption] = Field(default_factory=list)
    default: Any = None
    required: bool = False
    note: str = ""
    read_only: bool = Field(False, description="Shown, never saved: its value is read from `source` (BeaconTrack or Connections) and is in the section's values; a write is refused with 422.")
    source: str | None = Field(None, description="Where a read-only field's value comes from.")
    inactive: bool = Field(False, description="Saved, but nothing reads it yet: the page shows a muted 'Saved, not active yet' tag.")
    when: str | None = Field(None, description="Shown only when this other field of the section has one of when_in.")
    when_in: list[str] = Field(default_factory=list)
    options_by: str | None = Field(None, description="The options a person may pick depend on this other field of the section: options_map lists the allowed option values per value of it (a greyed option always stays, with its reason).")
    options_map: dict[str, list[str]] = Field(default_factory=dict)


class WorkflowSection(BaseModel):
    name: str
    fields: list[WorkflowField] = Field(default_factory=list)
    values: dict[str, Any] = Field(default_factory=dict, description="What is saved now (a person is an id, tick boxes a list).")
    editable: bool = Field(description="False for a type whose module is not built: the section is shown read-only.")
    needs_step: str | None = Field(None, description="The section applies only while the channel has a step with this agent action (for example research); the page leaves it out otherwise. What is saved stays.")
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
    display_name: str = Field(description="The spec name from the registry (the plan's own wording can carry extra words such as '(6 sequences)'). Show this one.")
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
    template_ready: bool = Field(False, description="The channel template is complete: owner, approver, persona, motion, at least one step in use and an output goal. Drives the 'Configured today' pill and the Open setup button.")
    template_gaps: list[str] = Field(default_factory=list, description="What is still missing for template_ready, in plain words.")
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


class WorkflowIdentity(BaseModel):
    """The channel's category and motions: worked out from the registry (the default), with an optional stored override."""

    category: str | None = Field(description="The category in effect: the override, or the default.")
    category_default: str | None = Field(description="From the channel list (the registry).")
    category_options: list[str]
    motions: list[str] = Field(description="The motions it feeds, in effect: the override, or the default.")
    motions_default: list[str]
    motion_options: list[str]
    overridden: bool = Field(description="True when the category or motions were set on this channel's setup.")


class WorkflowIdentityIn(BaseModel):
    category: str | None = Field(None, description="One of the seven categories; an empty string goes back to the default from the channel list.")
    motions: list[str] | None = Field(None, description="One or more of Be found, Be there, ABM, Advocacy; an empty list goes back to the default.")


class PreflightRow(BaseModel):
    """One input the AI-answers monitor or the Technical SEO audit needs, as the setup page's preflight table shows it."""

    section: str = Field(description="The setup section the row belongs to: AI-answers tracking or Audit.")
    key: str
    input: str = Field(description="What the input is, in plain words.")
    source: str = Field(description="Where it comes from.")
    state: Literal["ready", "missing", "to_build"] = Field(description="ready: sent with a value; missing: absent, empty or named by the refusal; to_build: the builder's dry run does not exist yet.")
    detail: str = ""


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
    identity: WorkflowIdentity
    last_changed_by: PersonRef | None = Field(None, description="Who made the newest change recorded for this channel (None when it was a data load or nothing is recorded).")
    last_changed_at: datetime | None = None
    recommended_gaps: list[str] = Field(default_factory=list, description="Required setup fields still empty that the Approve setup button and the slot gate do not ask for ('Section: Field'): recommended before the first piece publishes, never blocking Approve.")
    next_slot_on: date | None = Field(None, description="The publish date of the earliest slot of this channel that is not published yet (today or later); None when there is none.")
    preflight: list[PreflightRow] = Field(default_factory=list, description="AI answers and Audit only: what the monitor or audit needs, one row per input.")
    last_problem: str | None = Field(None, description="Why the newest run of this channel that needs attention needs it; None when none does.")


class WorkflowSetupBody(BaseModel):
    """What the setup page saves. Every part is optional: only what is sent changes. Sections map a section name to the fields sent for it."""
    status: str | None = Field(None, description="active, paused, draft or parked.")
    status_reason: str | None = Field(None, description="Why, when parking.")
    owner_user_id: uuid.UUID | None = None
    sections: dict[str, dict[str, Any]] = Field(default_factory=dict)
    steps: list[dict[str, Any]] | None = None
    identity: WorkflowIdentityIn | None = Field(None, description="Category and motions override (spec 4.1). Only what is sent changes.")


class WorkflowNewFlowBody(BaseModel):
    on: bool
