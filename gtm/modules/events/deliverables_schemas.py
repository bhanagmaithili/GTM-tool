"""What the event deliverables list returns."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class DeliverableRow(BaseModel):
    kind: Literal["task", "item"] = Field(description="A task already made for the person, or a checklist item they own that has no task (yet).")
    id: uuid.UUID
    title: str = Field(description="What is due, without the event's name.")
    due: date
    bucket: Literal["overdue", "due_today", "next_14_days"]
    event_id: uuid.UUID = Field(description="The event page is /events/<event_id>.")
    event_name: str
    task_id: uuid.UUID | None = None
    item_id: uuid.UUID | None = None


class MyDeliverables(BaseModel):
    workspace: Literal["sales", "marketing"]
    today: date
    overdue: list[DeliverableRow] = []
    due_today: list[DeliverableRow] = []
    next_14_days: list[DeliverableRow] = []
