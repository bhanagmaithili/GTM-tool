"""A record's tasks: open ones first by due date, then the latest closed ones.

Reads only. Creating, completing and deleting tasks write through the classic
/api/v1/tasks endpoints, which own assignment rules, reminders and the
system tasks the CRM raises by itself.
"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import String, Text, case, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import aliased

from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

router = APIRouter(prefix="/tasks", tags=["tasks"])

_tasks = table(
    "tasks",
    column("id", UUID), column("entity_type", String), column("entity_id", UUID), column("task_type", String),
    column("title", String), column("description", Text), column("status", String), column("priority", String),
    column("source", String), column("due_at"), column("assigned_to_id", UUID), column("created_by_id", UUID),
    column("completed_at"), column("created_at"), column("enrollment_id", UUID),
)  # fmt: skip

EntityType = Literal["contact", "deal", "company"]
CLOSED_SHOWN = 20


class RecordTask(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    status: str = Field(description="open, completed or dismissed")
    priority: str | None
    kind: Literal["manual", "sequence", "system"] = Field(description="Added by a person, a sequence step, or raised by the CRM.")
    due_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    created_at: UtcDatetime
    assignee: PersonRef | None
    created_by: PersonRef | None


@router.get("", response_model=list[RecordTask])
async def list_record_tasks(
    session: DbSession,
    _actor: CurrentActor,
    entity_type: EntityType,
    entity_id: uuid.UUID,
    closed: int = Query(CLOSED_SHOWN, ge=0, le=100, description="How many closed tasks to include, newest first."),
) -> list[RecordTask]:
    t, assignee, creator = _tasks, aliased(UserRecord), aliased(UserRecord)
    base = (
        select(t, assignee.name.label("assignee_name"), creator.name.label("creator_name"))
        .outerjoin(assignee, assignee.id == t.c.assigned_to_id)
        .outerjoin(creator, creator.id == t.c.created_by_id)
        .where(t.c.entity_type == entity_type, t.c.entity_id == entity_id)
    )
    open_rows = (
        await session.execute(base.where(t.c.status == "open").order_by(case((t.c.due_at.is_(None), 1), else_=0), t.c.due_at, t.c.created_at))
    ).all()
    closed_rows = (
        await session.execute(base.where(t.c.status != "open").order_by(t.c.completed_at.desc().nullslast(), t.c.created_at.desc()).limit(closed))
    ).all()
    return [
        RecordTask(
            id=row.id, title=row.title, description=row.description, status=row.status, priority=row.priority,
            kind="sequence" if row.enrollment_id or row.source == "cadence" else "manual" if row.task_type == "manual" else "system",
            due_at=row.due_at, completed_at=row.completed_at, created_at=row.created_at,
            assignee=PersonRef(id=row.assigned_to_id, name=row.assignee_name) if row.assignee_name else None,
            created_by=PersonRef(id=row.created_by_id, name=row.creator_name) if row.creator_name else None,
        )  # fmt: skip
        for row in [*open_rows, *closed_rows]
    ]
