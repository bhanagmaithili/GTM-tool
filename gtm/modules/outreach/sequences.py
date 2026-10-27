"""Reusable sequences (``sequences``, ``sequence_steps``) and their enrollments, read side.

Building, enrolling and advancing still write through the classic
/api/v1/sequences endpoints, which own the step tasks and the stop rules.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import Boolean, Integer, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.outreach.schemas import Enrollment, EnrollmentStep, SequenceDetail, SequenceRef, SequenceStep, SequenceSummary
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

sequences = table(
    "sequences", column("id", UUID), column("name", String), column("shared", Boolean), column("owner_id", UUID),
    column("created_at"), column("updated_at"),
)  # fmt: skip
steps = table(
    "sequence_steps", column("id", UUID), column("sequence_id", UUID), column("order", Integer), column("type", String),
    column("send_via", String), column("instantly_campaign_id", String), column("linkedin_category", String),
    column("delay_minutes", Integer),
)  # fmt: skip
enrollments = table(
    "enrollments", column("id", UUID), column("contact_id", UUID), column("sequence_id", UUID), column("enrolled_by", UUID),
    column("enrolled_at"), column("current_step", Integer), column("status", String), column("completed_at"),
)  # fmt: skip
tasks = table(
    "tasks", column("id", UUID), column("enrollment_id", UUID), column("step_id", UUID), column("status", String),
    column("due_at"), column("completed_at"), column("assigned_to_id", UUID), column("created_at"),
)  # fmt: skip

DONE_TASK = ("done", "completed")
# A step due "right away" isn't late the moment it's created.
OVERDUE_GRACE = timedelta(hours=1)


def _visible(actor: Actor):
    """Your own sequences plus the team's shared ones; nobody sees another rep's private sequence."""
    return or_(sequences.c.owner_id == actor.user_id, sequences.c.shared.is_(True))


def _step(row: Any) -> SequenceStep:
    return SequenceStep(
        id=row.id, order=row.order, type=row.type, delay_minutes=row.delay_minutes or 0, send_via=row.send_via,
        instantly_campaign_id=row.instantly_campaign_id, linkedin_category=row.linkedin_category,
    )  # fmt: skip


async def _steps_by_sequence(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[SequenceStep]]:
    found: dict[uuid.UUID, list[SequenceStep]] = defaultdict(list)
    if ids:
        for row in (await session.execute(select(steps).where(steps.c.sequence_id.in_(ids)).order_by(steps.c.order))).all():
            found[row.sequence_id].append(_step(row))
    return found


async def list_sequences(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID | None = None) -> list[SequenceDetail]:
    owner = aliased(UserRecord)
    active = func.count(enrollments.c.id).filter(enrollments.c.status == "active")
    stmt = (
        select(sequences, owner.name.label("owner_name"), active.label("active"), func.count(enrollments.c.id).label("total"))
        .outerjoin(owner, owner.id == sequences.c.owner_id)
        .outerjoin(enrollments, enrollments.c.sequence_id == sequences.c.id)
        .where(_visible(actor))
        .group_by(sequences.c.id, owner.name)
        .order_by(sequences.c.updated_at.desc())
    )
    if sequence_id is not None:
        stmt = stmt.where(sequences.c.id == sequence_id)
    rows = (await session.execute(stmt)).all()
    by_sequence = await _steps_by_sequence(session, [row.id for row in rows])
    return [
        SequenceDetail(
            id=row.id, name=row.name, shared=bool(row.shared),
            owner=PersonRef(id=row.owner_id, name=row.owner_name) if row.owner_name else None,
            step_count=len(by_sequence[row.id]), channels=[step.type for step in by_sequence[row.id]],
            active_enrollments=row.active, total_enrollments=row.total,
            can_edit=actor.is_admin or row.owner_id == actor.user_id, updated_at=row.updated_at,
            steps=by_sequence[row.id],
        )  # fmt: skip
        for row in rows
    ]


async def get_sequence(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID) -> SequenceDetail:
    found = await list_sequences(session, actor, sequence_id)
    if not found:
        raise NotFound("That sequence doesn't exist, or it's another rep's private sequence.")
    return found[0]


def summaries(details: list[SequenceDetail]) -> list[SequenceSummary]:
    return [SequenceSummary.model_validate(detail.model_dump(exclude={"steps"})) for detail in details]


def _state(task: Any, now: Any) -> str:
    if task is None:
        return "upcoming"
    if task.status in DONE_TASK:
        return "done"
    if task.status == "open":
        return "overdue" if task.due_at and task.due_at < now - OVERDUE_GRACE else "due"
    return "skipped"


async def prospect_enrollments(session: AsyncSession, prospect_id: uuid.UUID) -> list[Enrollment]:
    """Every enrollment of the prospect, newest first, with each step's task state."""
    enroller = aliased(UserRecord)
    rows = (
        await session.execute(
            select(enrollments, sequences.c.name, enroller.name.label("enroller_name"))
            .join(sequences, sequences.c.id == enrollments.c.sequence_id)
            .outerjoin(enroller, enroller.id == enrollments.c.enrolled_by)
            .where(enrollments.c.contact_id == prospect_id)
            .order_by(enrollments.c.enrolled_at.desc())
        )
    ).all()
    if not rows:
        return []
    by_sequence = await _steps_by_sequence(session, list({row.sequence_id for row in rows}))
    assignee = aliased(UserRecord)
    task_rows = (
        await session.execute(
            select(tasks, assignee.name.label("assignee_name"))
            .outerjoin(assignee, assignee.id == tasks.c.assigned_to_id)
            .where(tasks.c.enrollment_id.in_([row.id for row in rows]))
            .order_by(tasks.c.created_at)
        )
    ).all()
    latest: dict[tuple[uuid.UUID, uuid.UUID], Any] = {(t.enrollment_id, t.step_id): t for t in task_rows}
    now = utc_now_naive()
    result = []
    for row in rows:
        plan = by_sequence[row.sequence_id]
        step_rows = []
        for step in plan:
            task = latest.get((row.id, step.id))
            state = _state(task, now)
            if state == "upcoming" and row.status != "active":
                state = "skipped"  # never reached: the enrollment ended first
            step_rows.append(EnrollmentStep(
                number=step.order + 1, type=step.type, linkedin_category=step.linkedin_category, send_via=step.send_via,
                delay_minutes=step.delay_minutes, state=state, task_id=task.id if task is not None else None,
                due_at=task.due_at if task is not None else None, completed_at=task.completed_at if task is not None else None,
                assignee=PersonRef(id=task.assigned_to_id, name=task.assignee_name) if task is not None and task.assignee_name else None,
            ))  # fmt: skip
        result.append(Enrollment(
            id=row.id, sequence=SequenceRef(id=row.sequence_id, name=row.name), status=row.status,
            current_step=row.current_step or 1, total_steps=len(plan), enrolled_at=row.enrolled_at,
            completed_at=row.completed_at,
            enrolled_by=PersonRef(id=row.enrolled_by, name=row.enroller_name) if row.enroller_name else None,
            steps=step_rows,
        ))  # fmt: skip
    return result
