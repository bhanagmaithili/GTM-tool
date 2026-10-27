"""Tasks: your queue (and the team's), a task with its comments, a record's tasks, and the badge count.

Reads only. Creating, completing, rescheduling, reassigning, commenting and
deleting write through the classic /api/v1/tasks endpoints, which own the
permission rules, reminders, and the sequence moves a step task triggers.
"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from gtm.modules.tasks import repo
from gtm.modules.tasks.repo import DONE, OPEN, tasks
from gtm.modules.tasks.schemas import EntityType, QueueCounts, TaskCount, TaskDetail, TaskItem, TaskKind, TaskQueue
from gtm.platform.auth import CurrentActor
from gtm.platform.clock import local_day
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound

router = APIRouter(prefix="/tasks", tags=["tasks"])

Scope = Literal["mine", "delegated", "team"]
TimeZone = Query("UTC", max_length=64, description="Your time zone: 'today' and 'overdue' follow your clock.")


@router.get("", response_model=list[TaskItem])
async def list_record_tasks(
    session: DbSession,
    actor: CurrentActor,
    entity_type: EntityType,
    entity_id: uuid.UUID,
    closed: int = Query(20, ge=0, le=100, description="How many closed tasks to include, newest first."),
) -> list[TaskItem]:
    """A record's open tasks by due date, then its latest closed ones."""
    base = repo.base_query().where(repo.listed(), tasks.c.entity_type == entity_type, tasks.c.entity_id == entity_id)
    open_rows = (await session.execute(base.where(tasks.c.status == OPEN).order_by(*repo.open_order()))).all()
    closed_rows = (
        await session.execute(base.where(tasks.c.status.in_(DONE)).order_by(tasks.c.completed_at.desc().nullslast(), tasks.c.updated_at.desc()).limit(closed))
    ).all()
    return await repo.to_items(session, actor, [*open_rows, *closed_rows])


@router.get("/queue", response_model=TaskQueue)
async def get_task_queue(
    session: DbSession,
    actor: CurrentActor,
    scope: Scope = "mine",
    status: Literal["open", "done"] = "open",
    kind: TaskKind | None = None,
    entity_type: EntityType | None = None,
    assignee: uuid.UUID | None = Query(None, description="The team view, narrowed to one person."),
    q: str | None = Query(None, max_length=200),
    tz: str = TimeZone,
    limit: int = Query(100, ge=1, le=500, description="Closed tasks only: open ones always come back in full."),
    offset: int = Query(0, ge=0),
) -> TaskQueue:
    """Open tasks soonest first (overdue at the top), or the closed ones newest first.

    "mine" is what's assigned to you, "delegated" what you gave others, and
    "team" everyone's (the whole team works every record).
    """
    who = {
        "mine": tasks.c.assigned_to_id == actor.user_id,
        "delegated": (tasks.c.created_by_id == actor.user_id) & (tasks.c.assigned_to_id.is_distinct_from(actor.user_id)),
        "team": tasks.c.id.is_not(None) if assignee is None else tasks.c.assigned_to_id == assignee,
    }[scope]
    filters = [who, repo.listed()]
    if kind == "sequence":
        filters.append((tasks.c.enrollment_id.is_not(None)) | (tasks.c.source == "cadence"))
    elif kind == "suggested":
        filters.append((tasks.c.task_type == "system") & tasks.c.enrollment_id.is_(None) & tasks.c.source.is_distinct_from("cadence"))
    elif kind == "task":
        filters.append((tasks.c.task_type != "system") & tasks.c.enrollment_id.is_(None) & tasks.c.source.is_distinct_from("cadence"))
    if entity_type:
        filters.append(tasks.c.entity_type == entity_type)
    if q and q.strip():
        filters.append(repo.search(q))

    day = local_day(tz)
    due = tasks.c.due_at
    counted = (
        await session.execute(
            select(
                func.count().filter(tasks.c.status == OPEN),
                func.count().filter(tasks.c.status == OPEN, due < day.now),
                func.count().filter(tasks.c.status == OPEN, due >= day.now, due < day.end),
                func.count().filter(tasks.c.status == OPEN, due >= day.end),
                func.count().filter(tasks.c.status == OPEN, due.is_(None)),
                func.count().filter(tasks.c.status.in_(DONE)),
            ).where(*filters)
        )
    ).one()
    counts = QueueCounts(open=counted[0], overdue=counted[1], today=counted[2], upcoming=counted[3], no_date=counted[4], done=counted[5])
    if status == "open":
        stmt = repo.base_query().where(*filters, tasks.c.status == OPEN).order_by(*repo.open_order())
    else:
        stmt = (
            repo.base_query()
            .where(*filters, tasks.c.status.in_(DONE))
            .order_by(tasks.c.completed_at.desc().nullslast(), tasks.c.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
    rows = (await session.execute(stmt)).all()
    return TaskQueue(items=await repo.to_items(session, actor, rows), counts=counts)


@router.get("/count", response_model=TaskCount)
async def get_task_count(session: DbSession, actor: CurrentActor, tz: str = TimeZone) -> TaskCount:
    day = local_day(tz)
    mine = (repo.listed(), tasks.c.assigned_to_id == actor.user_id, tasks.c.status == OPEN)
    row = (await session.execute(select(func.count(), func.count().filter(tasks.c.due_at < day.end)).where(*mine))).one()
    return TaskCount(open=row[0], due_now=row[1])


@router.get("/{task_id}", response_model=TaskDetail)
async def get_task(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> TaskDetail:
    row = (await session.execute(repo.base_query().where(tasks.c.id == task_id))).first()
    if row is None:
        raise NotFound("That task doesn't exist, or it was deleted.")
    item = (await repo.to_items(session, actor, [row]))[0]
    return TaskDetail(**item.model_dump(), comments=await repo.task_comments(session, task_id))
