"""Request and response bodies of the Control panel's write endpoints."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanItemRow
from gtm.modules.tasks.recurrence import Recurrence
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Verdict = Literal["working", "too_early", "not_working"]
ItemType = Literal["task", "content", "campaign", "event_checklist", "conversion_fix"]
ItemSource = Literal["person", "audit_finding", "sequence", "checklist"]
ItemStatus = Literal["todo", "in_review", "blocked", "ready_to_post"]


class VerdictBody(BaseModel):
    verdict: Verdict
    reason: str = Field(min_length=1, max_length=2000, description="Why. Required every time the verdict is set or changed.")


class MotionChange(BaseModel):
    """Only the fields sent change."""

    purpose: str | None = Field(None, max_length=2000)
    goal: str | None = Field(None, max_length=2000)
    lead_user_ids: list[uuid.UUID] | None = None
    lead_note: str | None = Field(None, max_length=200)


class ChannelBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    owner_user_id: uuid.UUID | None = None
    owner_note: str | None = Field(None, max_length=200)
    rhythm: str | None = Field(None, max_length=200)
    works_in: str | None = Field(None, description="One of the places the owner works in (see How it feeds).")
    approver_user_id: uuid.UUID | None = None
    approver_note: str | None = Field(None, max_length=200)
    points_to_motion: str | None = Field(None, max_length=40, description="Make this a channel that points at another motion (for example events), read-only.")
    owner_role: str | None = Field(None, max_length=24, description="A role instead of a person: account_owner, product, client_step, named_answerer, demo_team, to_assign, host_to_name or marketing_agent.")
    approver_role: str | None = Field(None, max_length=24)
    tool: str | None = Field(None, max_length=200)
    measured_by: str | None = Field(None, max_length=300)
    state: str = "planned"
    state_reason: str | None = Field(None, max_length=300)


class ChannelChange(BaseModel):
    """Only the fields sent change. The state moves through its own endpoint, so a park always carries its reason."""

    name: str | None = Field(None, min_length=1, max_length=200)
    owner_user_id: uuid.UUID | None = None
    owner_note: str | None = Field(None, max_length=200)
    rhythm: str | None = Field(None, max_length=200)
    works_in: str | None = None
    approver_user_id: uuid.UUID | None = None
    approver_note: str | None = Field(None, max_length=200)
    points_to_motion: str | None = Field(None, max_length=40)
    owner_role: str | None = Field(None, max_length=24, description="A role instead of a person: account_owner, product, client_step, named_answerer, demo_team, to_assign, host_to_name or marketing_agent.")
    approver_role: str | None = Field(None, max_length=24)
    tool: str | None = Field(None, max_length=200)
    measured_by: str | None = Field(None, max_length=300)


class ChannelState(BaseModel):
    state: str
    reason: str | None = Field(None, max_length=300, description="Required for Parked and Blocked.")


class ChannelStateResult(BaseModel):
    channel: PlanChannelRow
    open_items: int = Field(description="Open action items under the channel: when it is parked these are flagged for the admin to cancel or keep.")
    resumed: int = Field(0, description="Recurring items made again because the channel restarted: one for each series left without an open item while it was stopped.")


class ItemBody(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    channel: str | None = None
    owner_id: uuid.UUID | None = None
    approver_id: uuid.UUID | None = None
    due_at: UtcDatetime | None = None
    done_when: str | None = Field(None, max_length=2000)
    recurrence: Recurrence | None = None
    item_type: ItemType = "task"
    source: ItemSource = "person"
    source_ref: str | None = Field(None, max_length=200, description="What made it: the audit finding, the sequence run or the checklist row.")
    status: ItemStatus = "todo"
    owner_role: str | None = Field(None, max_length=24, description="Used when no owner is named: resolved to a person or left on the admin queue.")
    approver_role: str | None = Field(None, max_length=24)
    account_id: uuid.UUID | None = Field(None, description="The client account the item is about; Account owner resolves through it.")
    campaign_ref: str | None = Field(None, max_length=80, description="Optional, Campaign items only: sequence:<id> or content_sequence:<id>. Read-only link; nothing is written to the campaign.")


class ItemChange(BaseModel):
    """Only the fields sent change. A new owner moves it to their My day and Tasks; a new due date moves it there too."""

    title: str | None = Field(None, min_length=1, max_length=500)
    channel: str | None = None
    owner_id: uuid.UUID | None = None
    approver_id: uuid.UUID | None = None
    due_at: UtcDatetime | None = None
    done_when: str | None = Field(None, max_length=2000)
    recurrence: Recurrence | None = None
    status: ItemStatus | None = None
    campaign_ref: str | None = Field(None, max_length=80)
    owner_role: str | None = Field(None, max_length=24)
    approver_role: str | None = Field(None, max_length=24)
    account_id: uuid.UUID | None = None


class CampaignChoice(BaseModel):
    ref: str
    kind: str
    kind_label: str
    name: str


class PlanItemPosted(BaseModel):
    url: str = Field(min_length=8, max_length=2000, description="Where it was posted: an http(s) address. Required.")


class PlanLogEntry(BaseModel):
    id: uuid.UUID
    at: UtcDatetime
    by: PersonRef | None = Field(description="Null is the System.")
    kind: str
    text: str


class PlanTrailEntry(BaseModel):
    id: uuid.UUID
    at: UtcDatetime
    by: PersonRef | None
    record_kind: str
    action: str
    field: str | None
    old_value: str | None
    new_value: str | None


class PlanItemResult(BaseModel):
    item: PlanItemRow
