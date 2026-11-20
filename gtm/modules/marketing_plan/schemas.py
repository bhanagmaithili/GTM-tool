from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Period = Literal["week", "month", "quarter"]


class PlanCounts(BaseModel):
    done: int = 0
    due: int = 0
    overdue: int = 0


class PlanChoice(BaseModel):
    value: str
    label: str


class PlanItemRow(BaseModel):
    id: uuid.UUID
    title: str
    motion_key: str | None
    motion_name: str | None
    channel: str | None
    owner: PersonRef | None
    approver: PersonRef | None
    due_at: UtcDatetime | None
    status: str = Field(description="todo, in_review, needs_approval, blocked, ready_to_post or done; overdue is derived (overdue=true), never stored.")
    status_label: str
    overdue: bool
    done_when: str | None
    conversion: bool = False
    item_type: str = "task"
    source: str = "person"
    source_ref: str | None = None
    published_link: str | None = None
    campaign_ref: str | None = Field(None, description="The outreach campaign or marketing run a Campaign item points at (read-only link).")
    campaign_name: str | None = None
    owner_role: str | None = None
    owner_role_label: str | None = None
    approver_role: str | None = None
    approver_role_label: str | None = None
    account_id: uuid.UUID | None = None
    recurrence: str | None = None
    recurrence_label: str | None = None
    unassigned: bool = Field(False, description="A role names the owner or approver but no person is chosen yet: it waits on the admin queue.")
    done_at: UtcDatetime | None = None
    channel_parked: bool = Field(False, description="Its channel is parked or blocked: the admin decides whether to cancel or keep the item.")


class PlanStandardPoint(BaseModel):
    key: str = Field(description="start, inputs, draft, chain, publish, status or measure.")
    label: str
    state: str = Field(description="yes (met), no (can be met, is not) or not_built (the CRM has no way to do it yet).")
    why: str


class PlanStandard(BaseModel):
    points: list[PlanStandardPoint] = Field(description="Rakesh's 7 points, in order.")
    ticks: int = Field(description="How many are met.")
    checked: int | None = Field(None, description="Pieces of the channel the Checker gave a verdict on; null while the CRM does not store Checker verdicts.")
    open_flags: int | None = Field(None, description="Pieces of the channel with a flag or fail verdict that are still draft, in review or sent back; null while verdicts are not stored.")


class PlanGate(BaseModel):
    key: str = Field(description="G0 to G10.")
    label: str
    state: str = Field(description="yes, no or not_built.")
    why: str


class PlanGates(BaseModel):
    gates: list[PlanGate] = Field(description="The 11 build gates, in order.")
    met: int


class PlanChainStep(BaseModel):
    label: str
    who: str | None = Field(description="The person's name, or for a role step the name of whoever holds the role.")
    role_label: str | None = Field(description="For a role step, the role in words (the product reviewer, the piece's author, the account owner).")
    nobody: bool = Field(description="A role step nobody holds yet: it stops a piece being sent and shows on Needs a person.")
    optional: bool
    stage: int = Field(1, description="The stage the step belongs to (video chains have more than one).")


class PlanChain(BaseModel):
    kind: str
    kind_label: str
    steps: list[PlanChainStep] = Field(description="Every step, in the order the Marketing workspace stores them.")


class PlanPointerEvent(BaseModel):
    name: str
    starts: date | None


class PlanPointer(BaseModel):
    motion_key: str
    motion_name: str
    events: int = Field(description="Upcoming events the Events module holds (Partnerships events are not counted).")
    next_event: PlanPointerEvent | None
    checklist_done: int
    checklist_total: int


class PlanLiveSource(BaseModel):
    """One column worked out from live records: the words, where they come from, when, and what is missing when nothing is bound."""
    text: str | None = None
    source: str | None = None
    as_of: UtcDatetime | None = Field(None, description="The period the number is for (the week or day it ends).")
    synced_at: UtcDatetime | None = Field(None, description="When the CRM wrote it (the sync time), shown beside the period.")
    missing: str | None = Field(None, description="Set when nothing is bound: what is missing, in plain words.")


class PlanSequenceRhythm(BaseModel):
    """A content sequence of the channel and how often it runs by itself, read-only beside the channel's Target output."""
    name: str
    own_rhythm: str = Field(description="The sequence's own Repeats in words: every week, every 14 days, every month.")
    follows_target: bool = Field(description="True while the channel has a Target output: the schedule then follows it and the sequence's own Repeats is not used.")


class PlanLive(BaseModel):
    """The grid's columns read from the records themselves. The stored plan values stay on the row as the fallback; nothing stored is changed."""
    owner: PersonRef | None = Field(None, description="Who the records say owns it: its approved content sequence, else who holds its open tasks or pieces.")
    owner_source: str | None = None
    owner_records: str | None = Field(None, description="Who the records point to (a content sequence or open tasks), as words, only when that differs from the plan's owner: a record is often just created by an admin.")
    output_text: str | None = Field(None, description="Actual output this period, counted from pieces and tasks: '2 posted, 1 approved'.")
    output_count: int = 0
    works_in_status: str | None = Field(None, description="exists = the place is built and holds rows for this channel; partly = built, no rows for this channel yet; needs_build = not built.")
    works_in_status_label: str | None = None
    works_in_why: str | None = None
    tool: PlanLiveSource = Field(default_factory=PlanLiveSource)
    measured_by: PlanLiveSource = Field(default_factory=PlanLiveSource)
    result: PlanLiveSource = Field(default_factory=PlanLiveSource)
    state: str | None = Field(None, description="The state the facts give; a person's decision states (parked, blocked, experiment, built but off, see Events, needs build) stay as recorded.")
    state_label: str | None = None
    state_reason: str | None = None
    state_final: bool = Field(False, description="True when the state shown is a person's recorded decision.")
    state_recorded_label: str | None = Field(None, description="The recorded state, only when the facts disagree with it.")
    facts_state_label: str | None = Field(None, description="What the facts show, when a recorded decision disagrees with them.")
    sequences: list[PlanSequenceRhythm] = Field(default_factory=list, description="The channel's content sequences with their own rhythm, for the edit form.")


class PlanChannelRow(BaseModel):
    id: uuid.UUID
    motion_key: str
    motion_name: str
    name: str
    owner: PersonRef | None
    owner_note: str | None
    points_to_motion: str | None = Field(None, description="Set on a channel that only points at another motion; it then reads that motion.")
    pointer: PlanPointer | None = None
    approval_chains: list[PlanChain] = Field(default_factory=list, description="The approval chain of each content kind the channel uses, as stored (Approval settings).")
    gates: PlanGates | None = Field(None, description="The build gates G0 to G10 for the channel.")
    standard: PlanStandard | None = Field(None, description="The 7-point Standard read from the CRM, per channel.")
    live: PlanLive = Field(default_factory=PlanLive, description="Owner, output, works-in, tool, measured by, result and state read from the live records.")
    owner_role: str | None = None
    owner_role_label: str | None = None
    approver_role: str | None = None
    approver_role_label: str | None = None
    rhythm: str | None
    target_count: int | None = Field(None, description="Target output: how many pieces per period; empty while not set.")
    target_per: str | None = Field(None, description="week, fortnight, month or once.")
    target_label: str | None = Field(None, description="The target in words: 1 per fortnight, Once.")
    works_in: str | None
    works_in_label: str | None
    works_in_status: str | None = Field(description="exists, partly or needs_build: whether the place the owner works in exists in the CRM.")
    works_in_status_label: str | None
    approver: PersonRef | None
    approver_note: str | None
    tool: str | None
    measured_by: str | None
    state: str
    state_label: str
    state_reason: str | None
    group: str = Field(description="running, planned or parked: the filter group.")
    result_so_far: str | None
    result_source: str | None
    result_as_of: UtcDatetime | None
    counts: PlanCounts
    open_findings: int = Field(0, description="Open audit findings filed under this channel.")
    high_findings: int = Field(0, description="Of those, the high-severity ones.")


class PlanTileRow(BaseModel):
    id: uuid.UUID
    label: str
    value: float | None
    target: float | None
    context: str | None
    source: str | None
    as_of: UtcDatetime | None
    progress: float | None = Field(description="Value as a share of target, 0 to 1; null without a target or a value.")
    bound: bool = Field(True, description="False when the tile has no source yet (nothing typed and nothing to read): the page says No source yet, never zero.")


class PlanMotionHeader(BaseModel):
    id: uuid.UUID
    key: str
    letter: str | None
    name: str
    purpose: str | None
    goal: str | None
    leads: list[PersonRef]
    lead_note: str | None
    verdict: str | None
    verdict_label: str | None
    verdict_reason: str | None
    verdict_set_by: PersonRef | None
    verdict_set_at: UtcDatetime | None
    verdict_due: bool = Field(False, description="True when there is no verdict or it was last set more than 7 days ago: the Friday review is due.")
    counts: PlanCounts
    headline: str | None = Field(description="The first Results tile as 'label: value', when it has a value.")


class PlanMotionPage(BaseModel):
    header: PlanMotionHeader
    period_label: str
    tiles: list[PlanTileRow]
    channels: list[PlanChannelRow]
    items: list[PlanItemRow]
    owners: list[PersonRef]
    states: list[PlanChoice] = Field(default_factory=list, description="The channel states an admin can choose.")
    works_in: list[PlanChoice] = Field(default_factory=list, description="The places an owner can work a channel in.")
    tasks_no_channel: int = Field(0, description="Open Marketing tasks that sit under no channel (blank, or a topic label that is not a channel of the plan): not counted in any channel row.")
    tool_options: list[PlanChoice] = Field(default_factory=list, description="The tools a channel can name: the connected tools and the ones already in use.")
    measured_options: list[PlanChoice] = Field(default_factory=list, description="What a channel can be measured by: this motion's tiles, the synced number families and the ones already in use.")


class PlanOwnerLoad(BaseModel):
    owner: PersonRef
    open: int
    overdue: int


class PlanUnassigned(BaseModel):
    kind: str = Field(description="item, channel or chain (an approval step of a kind of content piece that has no person behind its role)")
    id: uuid.UUID
    title: str
    motion_key: str
    motion_name: str
    channel: str | None
    side: str = Field(description="owner or approver")
    role: str
    role_label: str
    due_at: UtcDatetime | None


class PlanOverview(BaseModel):
    period_label: str
    motions: list[PlanMotionHeader]
    needs_approval: list[PlanItemRow]
    overdue: list[PlanItemRow]
    channels: list[PlanChannelRow]
    load: list[PlanOwnerLoad]
    plan_loaded: bool = Field(description="False until an admin has loaded the plan; the page then says so.")
    tasks_no_channel: int = Field(0, description="Open Marketing tasks that sit under no channel (blank, or a topic label that is not a channel of the plan): not counted in any channel row.")
