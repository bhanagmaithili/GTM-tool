"""
Outreach Sequence engine — enrollment and step advancement.

The whole point of this feature: reps reuse the exact same Call Disposition
Drawer / "Log LinkedIn touch" dialog / "Log Email" dialog they already use
from Prospecting. Nothing about those dialogs or their save behavior
changes. The only new thing is `complete_cadence_step`, called after that
same normal save succeeds, IF (and only if) the dialog was opened from a
cadence task — which is how a step actually advances.

delay_minutes anchoring: a step's delay_minutes is added to the moment the
PREVIOUS step was completed (self-correcting if a rep falls behind), not to
the original enrollment date. Step 1 anchors to enrollment.

A prospect with a terminal outcome (DNC, not interested, bounced,
unsubscribed, meeting booked — see disposition_effects.outreach_stop_reason)
can't be enrolled, and an enrollment that reaches one stops instead of
creating its next step.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.contact import Contact
from app.models.sequence import Enrollment, Sequence, SequenceStep
from app.models.task import Task
from app.services.disposition_effects import outreach_stop_reason

logger = logging.getLogger(__name__)

# Partial unique index from migration 140: one ACTIVE enrollment per contact.
_ONE_ACTIVE_ENROLLMENT_INDEX = "ix_enrollments_one_active_per_contact"


class AlreadyEnrolledError(ValueError):
    """The contact already has an active enrollment — a conflict (409), not bad input."""


async def _sequence_steps(session: AsyncSession, sequence_id: UUID) -> list[SequenceStep]:
    rows = (
        await session.execute(
            select(SequenceStep).where(SequenceStep.sequence_id == sequence_id).order_by(SequenceStep.order)
        )
    ).scalars().all()
    return list(rows)


_LINKEDIN_CATEGORY_LABEL = {"dm": "DM", "follow_up": "Follow up", "inmail": "In-mail"}


def _step_task_title(sequence_name: str, step_number: int, total_steps: int, step: SequenceStep) -> str:
    channel = {"email": "Email", "call": "Call", "linkedin": "LinkedIn"}.get(step.type, step.type.title())
    if step.type == "linkedin" and step.linkedin_category:
        channel = f"LinkedIn — {_LINKEDIN_CATEGORY_LABEL.get(step.linkedin_category, step.linkedin_category)}"
    return f"{sequence_name} — Step {step_number}/{total_steps}: {channel}"


async def _create_step_task(
    session: AsyncSession,
    *,
    enrollment: Enrollment,
    step: SequenceStep,
    step_number: int,
    total_steps: int,
    sequence_name: str,
    due_at: datetime,
    assigned_to_id: Optional[UUID] = None,
) -> Task:
    task = Task(
        entity_type="contact",
        entity_id=enrollment.contact_id,
        # The Tasks workspace endpoint only ever lists task_type in
        # {"manual", "system"} — a cadence task is rep-facing work, so it's
        # "manual" here; task.source="cadence" is what actually distinguishes
        # it everywhere else (Tasks page filter/chip, the webhook lookup).
        task_type="manual",
        title=_step_task_title(sequence_name, step_number, total_steps, step),
        status="open",
        priority="medium",
        source="cadence",
        due_at=due_at,
        enrollment_id=enrollment.id,
        step_id=step.id,
        created_by_id=enrollment.enrolled_by,
        # Lands in that rep's "My Queue" on the Tasks page. Step 1 goes to
        # whoever enrolled the contact; later steps follow the previous step's
        # assignee, so a prospect handed to a new owner (see
        # reassign_open_cadence_tasks) keeps their sequence with that owner.
        assigned_to_id=assigned_to_id or enrollment.enrolled_by,
    )
    session.add(task)
    await session.flush()
    return task


async def _dismiss_open_step_tasks(session: AsyncSession, enrollment_id: UUID, now: datetime) -> int:
    open_tasks = (
        await session.execute(
            select(Task).where(Task.enrollment_id == enrollment_id, Task.status == "open")
        )
    ).scalars().all()
    for t in open_tasks:
        t.status = "dismissed"
        t.completed_at = now
        t.updated_at = now
        session.add(t)
    return len(open_tasks)


async def _close_enrollment(
    session: AsyncSession,
    enrollment: Enrollment,
    *,
    status: str,
    now: datetime,
) -> int:
    """End an enrollment and dismiss its still-open step task(s) so nothing is
    left dangling in Tasks. Caller commits. Returns how many tasks closed."""
    enrollment.status = status
    enrollment.completed_at = now
    session.add(enrollment)
    return await _dismiss_open_step_tasks(session, enrollment.id, now)


async def enroll_contact(
    session: AsyncSession,
    *,
    contact_id: UUID,
    sequence_id: UUID,
    enrolled_by: UUID,
) -> Enrollment:
    """Enroll one contact into one sequence.

    Raises AlreadyEnrolledError if the contact already has an active
    enrollment (checked here, and by the partial unique index when two
    enrolls race past the check), ValueError for anything else invalid —
    including a prospect who must not get outreach any more.
    """
    existing = (
        await session.execute(
            select(Enrollment).where(Enrollment.contact_id == contact_id, Enrollment.status == "active")
        )
    ).scalars().first()
    if existing:
        raise AlreadyEnrolledError("Contact already has an active sequence enrollment")

    contact = await session.get(Contact, contact_id)
    stop_reason = outreach_stop_reason(contact) if contact else None
    if stop_reason:
        raise ValueError(f"This prospect is marked {stop_reason} and can't be enrolled in a sequence")

    steps = await _sequence_steps(session, sequence_id)
    if not steps:
        raise ValueError("Sequence has no steps")

    sequence = await session.get(Sequence, sequence_id)
    if not sequence:
        raise ValueError("Sequence not found")

    enrollment = Enrollment(
        contact_id=contact_id,
        sequence_id=sequence_id,
        enrolled_by=enrolled_by,
        current_step=1,
        status="active",
    )
    session.add(enrollment)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        if _ONE_ACTIVE_ENROLLMENT_INDEX in str(exc.orig):
            raise AlreadyEnrolledError("Contact already has an active sequence enrollment") from exc
        raise

    # Step 1 anchors to enrollment (now), not a prior step's completion.
    await _create_step_task(
        session,
        enrollment=enrollment,
        step=steps[0],
        step_number=1,
        total_steps=len(steps),
        sequence_name=sequence.name,
        due_at=datetime.utcnow() + timedelta(minutes=steps[0].delay_minutes),
    )
    await session.commit()
    await session.refresh(enrollment)
    return enrollment


async def complete_cadence_step(
    session: AsyncSession,
    *,
    task_id: UUID,
    contact_id: Optional[UUID] = None,
) -> Optional[Enrollment]:
    """Mark a cadence task's step complete and advance its Enrollment.

    Called after the SAME save that already happened in the reused Call /
    LinkedIn / Email dialogs — this never runs the underlying action itself,
    it only reacts to it having already succeeded. Silently no-ops if the
    task isn't a still-open cadence task (already completed, or not a
    cadence task at all) so a stale/duplicate call is harmless.

    The task is claimed with a conditional UPDATE (still 'open') before
    anything else, so a double submit — two tabs, a retried request, the
    Instantly webhook racing a click — advances the step once: the loser's
    UPDATE matches no row. When the caller knows which prospect was just
    saved, ``contact_id`` must be the task's prospect; a task id belonging to
    someone else is ignored instead of advancing their sequence.

    If the prospect has reached a terminal outcome, the enrollment stops
    here rather than creating the next step.
    """
    now = datetime.utcnow()
    claim = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == "open",
            Task.source == "cadence",
            Task.enrollment_id.is_not(None),
        )
        .values(status="completed", completed_at=now, updated_at=now)
        .returning(Task.enrollment_id, Task.entity_id, Task.assigned_to_id)
    )
    if contact_id is not None:
        claim = claim.where(Task.entity_type == "contact", Task.entity_id == contact_id)
    claimed = (await session.execute(claim)).first()
    if not claimed:
        return None
    enrollment_id, task_contact_id, assignee_id = claimed

    enrollment = (
        await session.execute(select(Enrollment).where(Enrollment.id == enrollment_id).with_for_update())
    ).scalars().first()
    if not enrollment or enrollment.status != "active":
        # The step's work was done; there is just no live enrollment to move.
        await session.commit()
        return None

    contact = await session.get(Contact, task_contact_id)
    stop_reason = outreach_stop_reason(contact) if contact else None
    if stop_reason:
        logger.info("Stopping enrollment %s: prospect is marked %s", enrollment.id, stop_reason)
        await _close_enrollment(session, enrollment, status="stopped", now=now)
        await session.commit()
        await session.refresh(enrollment)
        return enrollment

    steps = await _sequence_steps(session, enrollment.sequence_id)
    sequence = await session.get(Sequence, enrollment.sequence_id)
    next_index = enrollment.current_step  # 0-based index of the NEXT step (current_step is 1-based)

    if next_index < len(steps):
        next_step = steps[next_index]
        enrollment.current_step = next_index + 1
        session.add(enrollment)
        await _create_step_task(
            session,
            enrollment=enrollment,
            step=next_step,
            step_number=next_index + 1,
            total_steps=len(steps),
            sequence_name=sequence.name if sequence else "Sequence",
            due_at=now + timedelta(minutes=next_step.delay_minutes),
            assigned_to_id=assignee_id,
        )
    else:
        enrollment.status = "completed"
        enrollment.completed_at = now
        session.add(enrollment)

    await session.commit()
    await session.refresh(enrollment)
    return enrollment


async def remove_enrollment(session: AsyncSession, *, enrollment_id: UUID) -> None:
    """Stop a contact's active enrollment — used by the "remove/switch"
    control on the status line. Any still-open cadence task for it is
    dismissed rather than left dangling in Tasks.
    """
    enrollment = await session.get(Enrollment, enrollment_id)
    if not enrollment:
        return
    now = datetime.utcnow()
    if enrollment.status == "active":
        await _close_enrollment(session, enrollment, status="removed", now=now)
    else:
        # Already over (completed/stopped) — keep its outcome, just make sure
        # no step task is left open.
        await _dismiss_open_step_tasks(session, enrollment.id, now)
    await session.commit()


async def stop_contact_enrollments(session: AsyncSession, *, contact_id: UUID, reason: str) -> int:
    """End a prospect's active enrollment because they reached a terminal
    outcome (DNC, not interested, meeting booked, reply, unsubscribe, bounce).
    Its open step task is dismissed. Caller commits. Returns how many ended.
    """
    active = (
        await session.execute(
            select(Enrollment).where(Enrollment.contact_id == contact_id, Enrollment.status == "active")
        )
    ).scalars().all()
    now = datetime.utcnow()
    for enrollment in active:
        await _close_enrollment(session, enrollment, status="stopped", now=now)
        logger.info("Stopped enrollment %s for contact %s (%s)", enrollment.id, contact_id, reason)
    return len(active)


async def close_tasks_for_removed_steps(session: AsyncSession, *, step_ids: list[UUID]) -> int:
    """Before a sequence edit deletes trailing steps: an open task on one of
    them belongs to an enrollment that has already done every step the
    sequence still has, so the enrollment is complete — close the task rather
    than let the delete null its step_id (which hid its action in Tasks and
    left the enrollment active forever). Caller commits."""
    if not step_ids:
        return 0
    open_tasks = (
        await session.execute(
            select(Task).where(Task.step_id.in_(step_ids), Task.status == "open")
        )
    ).scalars().all()
    now = datetime.utcnow()
    for task in open_tasks:
        enrollment = await session.get(Enrollment, task.enrollment_id) if task.enrollment_id else None
        if enrollment and enrollment.status == "active":
            await _close_enrollment(session, enrollment, status="completed", now=now)
        task.status = "dismissed"
        task.completed_at = now
        task.updated_at = now
        session.add(task)
    return len(open_tasks)


async def retitle_open_step_tasks(
    session: AsyncSession,
    *,
    sequence_name: str,
    steps: list[SequenceStep],
) -> None:
    """Keep open step tasks' stored titles ("<name> — Step 2/4: Call") in step
    with an edited sequence (renamed, steps changed or removed). Caller commits."""
    if not steps:
        return
    position = {step.id: index for index, step in enumerate(steps)}
    open_tasks = (
        await session.execute(
            select(Task).where(Task.step_id.in_(list(position)), Task.status == "open")
        )
    ).scalars().all()
    for task in open_tasks:
        index = position[task.step_id]
        title = _step_task_title(sequence_name, index + 1, len(steps), steps[index])
        if task.title != title:
            task.title = title
            session.add(task)


async def reassign_open_cadence_tasks(
    session: AsyncSession,
    *,
    contact_id: UUID,
    assigned_to_id: UUID,
    from_user_id: Optional[UUID] = None,
) -> int:
    """Hand a prospect's open sequence-step tasks to their new owner.

    Call wherever a prospect's owner changes; later steps then follow too,
    because complete_cadence_step assigns each next step to the previous
    step's assignee. ``from_user_id`` limits the move to tasks the previous
    owner held, so an AE change doesn't pull the SDR's steps over. Caller
    commits. Returns how many tasks moved.
    """
    conditions = [
        Task.entity_type == "contact",
        Task.entity_id == contact_id,
        Task.source == "cadence",
        Task.status == "open",
        Task.assigned_to_id.is_distinct_from(assigned_to_id),
    ]
    if from_user_id is not None:
        conditions.append(Task.assigned_to_id == from_user_id)
    result = await session.execute(
        update(Task).where(*conditions).values(assigned_to_id=assigned_to_id, updated_at=datetime.utcnow())
    )
    return int(result.rowcount or 0)


async def follow_owner_change(
    session: AsyncSession,
    *,
    contact_id: UUID,
    previous_owner_id: Optional[UUID],
    new_owner_id: Optional[UUID],
) -> int:
    """Move the open sequence steps the previous owner held to the new owner.

    For the assignment paths (SDR or AE slot changes). Unassigning leaves the
    tasks where they are — someone still has to work them — and a first-time
    assignment has no previous holder to take them from.
    """
    if not previous_owner_id or not new_owner_id or previous_owner_id == new_owner_id:
        return 0
    return await reassign_open_cadence_tasks(
        session,
        contact_id=contact_id,
        assigned_to_id=new_owner_id,
        from_user_id=previous_owner_id,
    )
