"""The reference pool's request and answer shapes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.advocacy.schemas import AdvocacyCustomerRef as CustomerRef
from gtm.platform.schemas import PersonRef

PoolStatus = Literal["in_pool", "paused", "retired"]
RequestStatus = Literal["asking_agent", "proposed", "waiting_owner", "approved", "declined", "call_given", "cancelled"]


class PoolEntry(BaseModel):
    id: uuid.UUID
    account: CustomerRef
    status: PoolStatus
    contact_name: str | None
    contact_title: str | None
    contact_email: str | None
    industry: str | None
    region: str | None
    use_cases: list[str]
    notes: str | None
    times_used: int
    calls_given: int
    last_used_on: date | None
    usable: bool = Field(description="In the pool, with a granted, unexpired 'reference' permission on record. Only usable entries are offered for a request.")
    why_not: str | None = Field(description="Why it can't be used today, in plain words; null when it can.")


class PoolCreate(BaseModel):
    account_id: uuid.UUID
    contact_name: str | None = Field(None, max_length=200)
    contact_title: str | None = Field(None, max_length=200)
    contact_email: str | None = Field(None, max_length=320)
    industry: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=60)
    use_cases: list[str] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(None, max_length=2000)


class PoolChange(BaseModel):
    status: PoolStatus | None = None
    contact_name: str | None = Field(None, max_length=200)
    contact_title: str | None = Field(None, max_length=200)
    contact_email: str | None = Field(None, max_length=320)
    industry: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=60)
    use_cases: list[str] | None = Field(None, max_length=20)
    notes: str | None = Field(None, max_length=2000)


class ReferenceCandidate(BaseModel):
    pool_id: uuid.UUID
    account: CustomerRef
    score: float
    why: str
    owner: PersonRef | None = Field(description="Who would approve: the reference customer's account owner.")
    times_used: int
    last_used_on: date | None


class UseLine(BaseModel):
    kind: str
    by: PersonRef | None
    body: str | None
    created_at: datetime


class ReferenceRequest(BaseModel):
    id: uuid.UUID
    status: RequestStatus
    need: str
    industry: str | None
    region: str | None
    use_case: str | None
    for_account: CustomerRef | None
    requested_by: PersonRef | None
    agent_message: str | None = Field(description="What the agent (or the fallback) did, in plain words.")
    candidates: list[ReferenceCandidate]
    chosen: ReferenceCandidate | None
    owner: PersonRef | None
    decision_note: str | None
    decided_at: datetime | None
    call_given_on: date | None
    can_choose: bool = Field(description="You may pick one of the candidates: you made the request, or you're an admin, and it is waiting for a choice.")
    can_decide: bool = Field(description="You are the reference customer's account owner (or an admin) and it waits for your answer.")
    can_mark_call: bool
    created_at: datetime


class ReferenceRequestDetail(ReferenceRequest):
    log: list[UseLine]


class RequestCreate(BaseModel):
    need: str = Field(min_length=3, max_length=2000, description="What the prospect needs a reference to speak to.")
    for_account_id: uuid.UUID | None = Field(None, description="The prospect account the reference is for, when there is one.")
    industry: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=60)
    use_case: str | None = Field(None, max_length=120)


class ChooseBody(BaseModel):
    pool_id: uuid.UUID


class DecisionBody(BaseModel):
    note: str | None = Field(None, max_length=2000)


class CallGivenBody(BaseModel):
    meeting_id: uuid.UUID | None = None
    on: date | None = Field(None, description="The day the call happened; today if left out, never in the future.")


class ReferenceTally(BaseModel):
    pool: int
    usable: int
    requests_open: int
    calls_given: int
