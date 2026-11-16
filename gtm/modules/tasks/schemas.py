from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

TaskKind = Literal["task", "sequence", "suggested"]
EntityType = Literal["contact", "deal", "company", "event"]


class TaskRecord(BaseModel):
    """What the task is about: a prospect, a deal, an account or an event."""

    type: Literal["contact", "deal", "company", "sequence", "event"]  # a campaign, for the missing-data notice
    id: uuid.UUID
    name: str
    subtitle: str | None = Field(description="A prospect's title and account; a deal's account; an account's domain; an event's first day.")


class TaskProspect(BaseModel):
    """The person on a prospect task, with what calling or logging a touch needs."""

    id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    linkedin_url: str | None
    timezone: str | None
    timezone_source: str | None = Field(None, description="verified, inferred or fallback (spec 53.6). A fallback is Time zone unknown, and never blocks a call.")
    sequence_status: str | None
    linkedin_status: str | None


class TaskStep(BaseModel):
    """A sequence step this task stands for."""

    sequence_id: uuid.UUID
    sequence_name: str
    number: int
    total: int
    type: str = Field(description="email, call, linkedin, whatsapp, task or instantly")
    send_via: str | None
    linkedin_category: str | None
    email_mode: str | None = Field(None, description="An email step: auto (sent for you) or review (you check it, then send).")


class TaskItem(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    status: str = Field(description="open, needs_approval, completed or dismissed")
    priority: str | None
    kind: TaskKind = Field(description="Added by a person, a sequence step, or suggested by the CRM.")
    due_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    assignee: PersonRef | None
    created_by: PersonRef | None
    record: TaskRecord | None
    program: str | None = Field(None, description="A Marketing task's program, from the admin-edited list; null for every other task.")
    channel: str | None = Field(None, description="The channel under its program, from the program's own choices.")
    approver: PersonRef | None = Field(None, description="Who approves it once it is done.")
    done_when: str | None = Field(None, description="What done means, in the plan's words.")
    recurrence: str | None = Field(None, description="weekly or monthly; null for a one-off.")
    depends_on_id: uuid.UUID | None = Field(None, description="The task this one waits for (shown, not enforced).")
    approved_at: UtcDatetime | None = Field(None, description="When the approver approved it.")
    reply_signal_id: uuid.UUID | None = Field(None, description="A newsletter reply this task follows up: the marketing signal to mark acted on.")
    prospect: TaskProspect | None
    step: TaskStep | None
    comment_count: int
    recommended_action: str | None = Field(description="A suggested task's one-click action, or what an agent or the migration left this task for.")
    can_manage: bool = Field(description="You may complete, reschedule, reassign and comment: the assignee, its creator or an admin.")
    can_delete: bool = Field(description="Its creator or an admin.")


class TaskComment(BaseModel):
    id: uuid.UUID
    body: str
    author: PersonRef | None
    at: UtcDatetime


class TaskDetail(TaskItem):
    comments: list[TaskComment]


class QueueCounts(BaseModel):
    """Open tasks in the view by when they're due (your time zone), plus the closed ones."""

    open: int
    overdue: int
    today: int
    upcoming: int
    no_date: int
    done: int
    needs_approval: int = Field(0, description="Marketing: tasks in the view that are done and waiting for their approver.")


class TaskQueue(BaseModel):
    items: list[TaskItem]
    counts: QueueCounts
