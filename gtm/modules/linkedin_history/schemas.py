"""Watchtower's side of the history import, and Settings > Watchtower's (spec 48.3)."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class HistoryConfig(BaseModel):
    enabled: bool = Field(description="The switch is on and this rep may import. False: do nothing.")
    run_id: uuid.UUID | None = Field(description="The open request; none means Watchtower must not start.")
    requested_at: UtcDatetime | None
    done_at: UtcDatetime | None = Field(description="When this rep's last real import finished.")
    test: bool = Field(description="The open request is a test import.")
    max_conversations: int
    max_messages_per_thread: int
    batch_size: int


class HistoryMessage(BaseModel):
    direction: Literal["sent", "received"]
    sent_label: str | None = Field(None, max_length=64)
    sent_at: UtcDatetime = Field(description="The best estimate of when, from LinkedIn's day label; never after now.")
    text: str = Field(description="As read, trimmed. At most 8,000 characters.")


class HistoryConversation(BaseModel):
    thread_url: str = Field(max_length=500)
    person_name: str | None = Field(None, max_length=200)
    person_url: str = Field(max_length=500)
    messages: list[HistoryMessage] = Field(min_length=1, description="At most 30, newest last.")


class HistoryBatchNumber(BaseModel):
    n: int = Field(ge=1)
    of: int = Field(ge=1)


class HistoryStop(BaseModel):
    reason: Literal["warning", "checkpoint", "outside_hours", "not_own_account", "sending_in_progress"]
    detail: str | None = Field(None, max_length=500)


class HistoryBatch(BaseModel):
    run_id: uuid.UUID
    batch: HistoryBatchNumber
    test: bool = False
    conversations: list[HistoryConversation] = Field(default_factory=list, description="At most 10.")
    stopped: HistoryStop | None = None


class HistoryBatchResult(BaseModel):
    run_id: uuid.UUID
    batch: int
    matched: int = Field(description="Conversations with someone in the CRM.")
    imported: int = Field(description="Messages added.")
    skipped_unmatched: int = Field(description="Conversations with nobody in the CRM: nothing about them is kept.")
    skipped_duplicate: int = Field(description="Messages already kept.")
    flagged_opt_out: int = Field(description="People whose message reads as an opt-out, for the rep to review.")
    done: bool


class HistoryError(BaseModel):
    code: str
    detail: str


class HistoryRunView(BaseModel):
    id: uuid.UUID
    test: bool
    status: str
    requested_at: UtcDatetime
    requested_by: PersonRef | None
    batches_in: int
    batches_total: int | None
    conversations: int
    matched: int
    unmatched: int
    imported: int
    duplicates: int
    flagged: int
    stop_reason: str | None
    stop_detail: str | None
    last_at: UtcDatetime | None
    done_at: UtcDatetime | None


class HistoryRep(BaseModel):
    user: PersonRef
    last: HistoryRunView | None = Field(description="Their latest import, open or finished.")
    test_items: int = Field(0, description="What their test imports found, waiting to be cleared.")


class OptOutReview(BaseModel):
    prospect: PersonRef
    account: str | None
    text: str | None
    flagged_at: UtcDatetime


class HistoryOverview(BaseModel):
    enabled: bool
    can_manage: bool = Field(description="An admin: the switch, and requests for anyone.")
    reps: list[HistoryRep]
    opt_outs: list[OptOutReview] = Field(description="Possible opt-outs from imported messages, for a rep to confirm or dismiss.")


class HistorySwitch(BaseModel):
    enabled: bool


class HistoryRequest(BaseModel):
    test: bool = False
