"""The Marketing My day answer: one deduped list of what is on the person's plate (X-11 contract, GET /marketing/my-day)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Group = Literal["overdue", "today", "this_week", "later", "no_date"]
Tag = Literal["london_event", "review", "planning", "lead", "audit_finding", "measure", "task"]
Tab = Literal["my_day", "upcoming", "done", "team"]
OpenAs = Literal["task", "piece", "event", "finding"]

TAG_LABELS: dict[str, str] = {"london_event": "London event", "review": "Review", "planning": "Planning", "lead": "Lead", "audit_finding": "Audit finding", "measure": "Measure", "task": "Task"}


class MyDayItem(BaseModel):
    key: str = Field(description='"task:<uuid>", "piece:<uuid>" or "event_item:<uuid>".')
    source_kind: str
    source_id: str
    title: str
    owner_id: uuid.UUID | None
    owner_name: str | None
    due_on: date | None
    group: Group
    tag: Tag
    tag_label: str
    event_name: str | None = None
    status: str
    open_as: OpenAs
    open_id: str
    task_id: uuid.UUID | None = None
    reason: str | None = Field(None, description="One line under the title, from the item's kind: why it is on the list and what happens next.")
    link: str | None = Field(None, description="Where the item is worked on, when it is not the default place for its kind (a backlog channel and tab): the row opens this link.")


class MyDayCounts(BaseModel):
    overdue: int
    today: int
    this_week: int
    later: int
    no_date: int = Field(description="Open items with no date: listed last on My day and on Upcoming.")
    to_approve: int = Field(0, description="What the 'Waiting for your approval' tile shows: pieces whose current step is yours, the same number as Review & send's To approve tab and the Review load's 'Waiting for you'.")
    open: int = Field(description="What the 'Your open tasks' tile shows: the number of items on the My day tab (overdue, today, this week and no date).")


class TagCount(BaseModel):
    tag: Tag
    label: str
    n: int


class TeamRow(BaseModel):
    user_id: uuid.UUID
    name: str
    open: int
    overdue: int
    waiting_approval: int = Field(description="The person's OWN tasks parked at needs_approval ('Their tasks awaiting approval').")
    approvals_waiting: int = Field(0, description="Approvals waiting ON the person: pieces in review and tasks at needs_approval where they are the approver ('Approvals waiting on them').")


class StaleApproval(BaseModel):
    key: str = Field(description='"piece:<uuid>" or "task:<uuid>".')
    title: str
    owner_id: uuid.UUID | None = Field(description="Who is waiting: the piece's author or the task's assignee.")
    owner_name: str | None
    approver_id: uuid.UUID | None = None
    approver_name: str | None = None
    waiting_since: datetime
    open_as: OpenAs
    open_id: str


class MyDayAnswer(BaseModel):
    tab: Tab
    today: date
    counts: MyDayCounts
    tags: list[TagCount]
    items: list[MyDayItem]
    team: list[TeamRow] | None = None
    stale_approvals: list[StaleApproval] | None = Field(None, description="Tab team, leaders only: approvals waiting more than two days, longest first.")
