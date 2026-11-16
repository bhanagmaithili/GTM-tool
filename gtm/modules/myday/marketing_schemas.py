"""The Marketing My day answer: one deduped list of what is on the person's plate (X-11 contract, GET /marketing/my-day)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Group = Literal["overdue", "today", "this_week", "later"]
Tag = Literal["london_event", "review", "lead", "audit_finding", "measure", "task"]
Tab = Literal["my_day", "upcoming", "done", "team"]
OpenAs = Literal["task", "piece", "event", "finding"]

TAG_LABELS: dict[str, str] = {"london_event": "London event", "review": "Review", "lead": "Lead", "audit_finding": "Audit finding", "measure": "Measure", "task": "Task"}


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


class MyDayCounts(BaseModel):
    overdue: int
    today: int
    this_week: int
    later: int
    open: int = Field(description="What the 'Your open tasks' tile shows: the number of items on the My day tab.")


class TagCount(BaseModel):
    tag: Tag
    label: str
    n: int


class TeamRow(BaseModel):
    user_id: uuid.UUID
    name: str
    open: int
    overdue: int
    waiting_approval: int


class MyDayAnswer(BaseModel):
    tab: Tab
    today: date
    counts: MyDayCounts
    tags: list[TagCount]
    items: list[MyDayItem]
    team: list[TeamRow] | None = None
