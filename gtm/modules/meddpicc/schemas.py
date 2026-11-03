from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

RequestStatus = Literal["waiting", "approved", "declined", "withdrawn", "moved_anyway"]


class ItemCheck(BaseModel):
    key: str
    label: str
    needed: int = Field(description="The level the stage asks, 1 to 3 (Identified, Validated, Confirmed).")
    level: int = Field(description="The AE's own level, 0 to 3.")
    supports: int | None = Field(description="The level Beacon AI's latest read of the notes backs; None when the notes changed since, or there's been no read.")
    why: str | None = Field(description="Why the notes back that level, in Beacon AI's words.")
    state: Literal["ok", "level", "unread", "notes"] = Field(description="ok; level: the AE's level is short; unread: the notes need reading; notes: they don't back the level.")
    problem: str | None


class StageRequestView(BaseModel):
    id: uuid.UUID
    deal_id: uuid.UUID
    from_stage: str
    to_stage: str
    to_label: str
    missing: list[str]
    reason: str
    requested_by: PersonRef | None
    status: RequestStatus
    decided_by: PersonRef | None
    decision_note: str | None
    created_at: UtcDatetime
    decided_at: UtcDatetime | None


class Readiness(BaseModel):
    stage: str
    stage_label: str
    exempt: bool = Field(description="A move backward, into a closed stage, or to where the deal is: nothing is asked.")
    items: list[ItemCheck] = Field(description="Everything the stage asks, stages before it included, in order.")
    ready: bool
    read_at: UtcDatetime | None
    read_note: str | None = Field(description="Why the notes couldn't be read just now, when they couldn't.")
    request: StageRequestView | None = Field(description="The deal's request waiting on the Head of Sales, if there is one.")
    can_ask: bool = Field(description="You can ask the Head of Sales to approve this move.")
    can_move_anyway: bool = Field(description="You approve moves yourself, so you can move it anyway with a reason.")
    can_approve: bool = Field(description="You can approve or decline the waiting request.")


class AskToMove(BaseModel):
    to_stage: str
    reason: str = Field(min_length=10, max_length=2000, description="Why the deal should move although it's short.")


class Decline(BaseModel):
    note: str = Field(min_length=3, max_length=2000, description="What the AE should do first.")


class PendingDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    stage_label: str
    missing: list[str]


class PendingDeals(BaseModel):
    deals: list[PendingDeal] = Field(description="The AE's deals whose MEDDPICC is behind what their stage asks, in the order the reminder lists them.")
