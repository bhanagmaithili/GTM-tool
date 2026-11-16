"""A Marketing task's life after "done": approval, and the next one of a repeating task.

A task with an approver is not finished when its owner says so: it goes to "Needs approval" and waits for that person (or an admin) to approve it or send it back.
The owner can only approve their own task when they are the approver. A repeating task makes its next one when it is finally completed, due a week or a month after the
previous DUE date (not after the day it was finished), so a late week does not slide every later one. Nothing here sends anything.
"""
from __future__ import annotations

import calendar
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import column, insert, select, table, update
from sqlalchemy import Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import workspace
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive
from gtm.modules.tasks.repo import tasks

NEEDS_APPROVAL = "needs_approval"
_comments = table("task_comments", column("id", UUID), column("task_id", UUID), column("body", Text), column("created_by_id", UUID), column("created_at"))


def next_due(due: datetime | None, recurrence: str, finished: datetime) -> datetime:
    """A week, or a calendar month (the day clamped to the month's end), after the previous due date; after the finishing day when it had none."""
    base = due or finished
    if recurrence == "weekly":
        return base + timedelta(days=7)
    month = base.month % 12 + 1
    year = base.year + (1 if base.month == 12 else 0)
    return base.replace(year=year, month=month, day=min(base.day, calendar.monthrange(year, month)[1]))


def gate(task: Any, wanted: str, actor_id: uuid.UUID) -> str:
    """The status to store when someone sets `wanted` on a Marketing task (works on the classic ORM row or a Core row).

    Completing a task that has an approver, by anyone but the approver, parks it at Needs approval; only the approver finishes it. Anything else passes through.
    """
    if getattr(task, "workspace", None) != workspace.MARKETING:
        return wanted
    needs = task.approver_id is not None and task.approved_at is None
    if wanted in ("completed", NEEDS_APPROVAL):
        if needs and actor_id != task.approver_id:
            return NEEDS_APPROVAL
        return "completed"
    if wanted == "dismissed" and task.status == NEEDS_APPROVAL and actor_id != task.approver_id:
        raise Forbidden("Only the approver can close a task that is waiting for approval.")
    return wanted


def stamp_approval(task: Any, actor_id: uuid.UUID, now: datetime) -> None:
    """When the approver finishes it themselves, that is the approval."""
    if getattr(task, "workspace", None) != workspace.MARKETING:
        return  # a classic task (no workspace, or a minimal stand-in) has no approval to stamp
    if task.approver_id == actor_id and task.approved_at is None and task.status == "completed":
        task.approved_at, task.approved_by_id = now, actor_id


async def spawn_next(session: AsyncSession, task_id: uuid.UUID) -> uuid.UUID | None:
    """Make the next task of a repeating one that was just completed. Safe to call twice: an identical open one is not made again."""
    row = (await session.execute(select(tasks).where(tasks.c.id == task_id))).first()
    if row is None or row.workspace != workspace.MARKETING or row.status != "completed" or row.recurrence not in ("weekly", "monthly"):
        return None
    due = next_due(row.due_at, row.recurrence, row.completed_at or utc_now_naive())
    same = await session.scalar(select(tasks.c.id).where(tasks.c.workspace == workspace.MARKETING, tasks.c.status == "open", tasks.c.title == row.title, tasks.c.due_at == due,
                                                           tasks.c.assigned_to_id.is_not_distinct_from(row.assigned_to_id), tasks.c.program.is_not_distinct_from(row.program)))
    if same is not None:
        return None
    new_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(insert(tasks).values(
        id=new_id, entity_type=row.entity_type, entity_id=row.entity_id if row.entity_type != "marketing" else new_id, task_type="manual", title=row.title, description=row.description,
        status="open", priority=row.priority, source="manual", due_at=due, assigned_to_id=row.assigned_to_id, created_by_id=row.created_by_id, program=row.program, channel=row.channel,
        approver_id=row.approver_id, done_when=row.done_when, recurrence=row.recurrence, created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip
    return new_id


async def _waiting(session: AsyncSession, task_id: uuid.UUID, actor_id: uuid.UUID, is_admin: bool):
    row = (await session.execute(select(tasks).where(tasks.c.id == task_id, tasks.c.workspace == workspace.MARKETING))).first()
    if row is None:
        raise NotFound("That Marketing task doesn't exist.")
    if row.status != NEEDS_APPROVAL:
        raise Unprocessable("That task isn't waiting for approval.")
    if not (is_admin or actor_id == row.approver_id):
        raise Forbidden("Only its approver or an admin can approve it.")
    return row


async def approve(session: AsyncSession, task_id: uuid.UUID, actor_id: uuid.UUID, is_admin: bool) -> uuid.UUID | None:
    """Approve: the task is completed, stamped with who approved it and when, and a repeating one makes its next. Returns the next task's id, if any."""
    await _waiting(session, task_id, actor_id, is_admin)
    now = utc_now_naive()
    await session.execute(update(tasks).where(tasks.c.id == task_id).values(status="completed", completed_at=now, approved_at=now, approved_by_id=actor_id, updated_at=now))
    made = await spawn_next(session, task_id)
    await session.commit()
    return made


async def send_back(session: AsyncSession, task_id: uuid.UUID, actor_id: uuid.UUID, is_admin: bool, note: str) -> None:
    """Send it back to its owner, open again, with the approver's note as a comment (the reason is required)."""
    note = note.strip()
    if not note:
        raise Unprocessable("Say what needs changing.")
    await _waiting(session, task_id, actor_id, is_admin)
    now = utc_now_naive()
    await session.execute(update(tasks).where(tasks.c.id == task_id).values(status="open", completed_at=None, updated_at=now))
    await session.execute(insert(_comments).values(id=uuid.uuid4(), task_id=task_id, body=f"Sent back: {note}", created_by_id=actor_id, created_at=now))
    await session.commit()
