"""What the review queue and its reasons panel exchange."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.events.accounts_schemas import EventAccount, Group
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

ReviewState = Literal["pending", "approved", "ignored"]


class EventReviewIn(BaseModel):
    comment: str | None = Field(default=None, max_length=2000, description="Why. Required to ignore, re-open or send an event's rows back to review; optional to approve.")


class EventReviewGroup(BaseModel):
    group: Group
    pending: int = Field(description="Rows of this group waiting for review.")
    eligible: int = Field(description="Waiting rows tied to a real account with no blocking flag: the ones a bulk approval would add.")
    flagged: int = Field(description="Waiting rows that need a look one by one (unlinked, loose match, set aside, on hold, partner-only).")


class EventBulkIn(BaseModel):
    group: Group
    expected_count: int = Field(ge=0, description="How many rows the person saw as ready to approve. A different number now answers 409 with the fresh count and approves nothing.")
    comment: str | None = Field(default=None, max_length=2000)


class EventBulkSkipped(BaseModel):
    row: uuid.UUID
    reason: str


class EventBulkDone(BaseModel):
    approved: int
    skipped: list[EventBulkSkipped] = Field(default_factory=list)


class EventReviewQueue(BaseModel):
    event_id: uuid.UUID
    state: ReviewState
    can_approve: bool = Field(description="True for holders of the approve capability and admins. Others read the queue only.")
    pending: int
    ignored: int
    approved: int
    by_group: dict[str, int]
    groups: list[EventReviewGroup] = Field(default_factory=list, description="For the waiting rows, per group: how many wait, can be approved together and need a look.")
    items: list[EventAccount]


class EventReviewDone(BaseModel):
    row_id: uuid.UUID
    review_state: ReviewState


class EventReopenAllDone(BaseModel):
    reopened: int = Field(description="How many import rows went back to pending. Nothing was re-imported; owners and matches are kept.")


class EventReviewFlag(BaseModel):
    key: str
    label: str
    blocking: bool = Field(description="True when the usual enrol checks would stop people at this account, or the row can't be approved as it is.")
    detail: str | None = None


class EventReviewDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    owner: PersonRef | None = None
    updated_at: UtcDatetime | None = None


class EventReviewPeople(BaseModel):
    total: int
    do_not_contact: int
    unsubscribed: int
    sequence_id: uuid.UUID | None = None
    will_start: int | None = Field(None, description="Only when a sequence was named: how many people a Start would pick (read-only check).")
    left_out: int | None = None
    left_out_reasons: dict[str, int] = Field(default_factory=dict)
    note: str | None = None


class EventReviewHistoryLine(BaseModel):
    state: ReviewState
    comment: str | None = None
    by: PersonRef | None = None
    at: UtcDatetime


class EventReviewDetail(BaseModel):
    row_id: uuid.UUID
    event_id: uuid.UUID
    account_id: uuid.UUID | None = None
    name: str
    review_state: ReviewState
    group: Group
    rule: str = Field(description="The exact rule that put the account in its group, with the record it came from.")
    deal: EventReviewDeal | None = Field(None, description="The Closed Won deal (customer) or the open deal (active deal) behind the group.")
    prospected_by: list[str] = Field(default_factory=list, description="For already prospected: which of status, people or a deal made it so.")
    flags: list[EventReviewFlag]
    suggested_id: uuid.UUID | None = None
    suggested_name: str | None = None
    ae: PersonRef | None = None
    sdr: PersonRef | None = None
    people: EventReviewPeople
    history: list[EventReviewHistoryLine]
    can_approve_now: bool = Field(description="False while a blocker such as an unlinked row stops an approval.")
