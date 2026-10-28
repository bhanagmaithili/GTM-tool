"""The classic app's way into sequences, which now live in gtm.modules.sequences (rebuilt 2026-10-28).

The call screen, the task endpoints, the assignment paths, dispositions, account set-asides and the Instantly
webhook all move people through sequences; each of those calls one of these, and the engine does the rest. Every
function commits nothing unless it says so, matching what its callers expect.
"""
from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

logger = logging.getLogger(__name__)

# The reasons classic callers pass, mapped to the engine's stop reasons.
_REASONS = (
    ("repl", "replied"), ("bounce", "bounced"), ("unsubscrib", "unsubscribed"), ("opt", "unsubscribed"), ("meeting", "meeting_booked"),
    ("booked", "meeting_booked"), ("not interested", "not_interested"), ("not_interested", "not_interested"), ("do not contact", "do_not_contact"),
    ("dnc", "do_not_contact"), ("dnd", "do_not_contact"), ("disabled", "account_disabled"), ("set aside", "account_disabled"),
    ("not_a_fit", "account_disabled"),
)  # fmt: skip


def _reason(text: str) -> str:
    lowered = (text or "").lower()
    return next((key for marker, key in _REASONS if marker in lowered), "removed")


async def complete_cadence_step(session: AsyncSession, *, task_id: UUID, contact_id: Optional[UUID] = None) -> bool:
    """A step's task was done (call logged, LinkedIn touch, marked complete): the next step follows. Commits."""
    from gtm.modules.sequences import engine

    advanced = await engine.complete_task(session, task_id, contact_id=contact_id)
    await session.commit()
    return advanced


async def skip_cadence_step(session: AsyncSession, *, task_id: UUID) -> None:
    """A step's task was dismissed or deleted: that step is skipped and the next one follows. Commits."""
    from gtm.modules.sequences import engine
    from gtm.modules.sequences.models import RunRecord
    from gtm.modules.sequences.vocabulary import OPEN_RUN

    run = (await session.execute(select(RunRecord).where(RunRecord.task_id == task_id, RunRecord.status.in_(OPEN_RUN)))).scalars().first()
    if run is not None:
        await engine.skip(session, run)
    await session.commit()


async def remove_enrollment(session: AsyncSession, *, enrollment_id: UUID) -> None:
    """Take someone out of their sequence. Commits."""
    from gtm.modules.sequences import engine
    from gtm.modules.sequences.models import EnrollmentRecord

    enrollment = await session.get(EnrollmentRecord, enrollment_id)
    if enrollment is not None:
        await engine.end(session, enrollment, "removed")
    await session.commit()


async def stop_contact_enrollments(session: AsyncSession, *, contact_id: UUID, reason: str) -> int:
    """End a prospect's sequence because they reached an outcome (replied, booked, bounced, opted out, …). Caller commits."""
    from gtm.modules.sequences import engine, inbound
    from gtm.modules.sequences.models import EnrollmentRecord
    from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT

    key = _reason(reason)
    if key == "replied":
        return await inbound.on_reply(session, contact_id)
    open_ = (await session.execute(select(EnrollmentRecord).where(
        EnrollmentRecord.contact_id == contact_id, EnrollmentRecord.status.in_(OPEN_ENROLLMENT)))).scalars().all()  # fmt: skip
    for enrollment in open_:
        await engine.end(session, enrollment, key)
        logger.info("Stopped enrollment %s for contact %s (%s)", enrollment.id, contact_id, reason)
    return len(open_)


async def reassign_open_cadence_tasks(session: AsyncSession, *, contact_id: UUID, assigned_to_id: UUID, from_user_id: Optional[UUID] = None) -> int:
    """A prospect's new owner takes over their sequence: it sends as them, and their tasks are theirs. Caller commits."""
    from gtm.modules.sequences import engine

    return await engine.follow_owner_change(session, contact_id, assigned_to_id, from_user_id)


async def follow_owner_change(session: AsyncSession, *, contact_id: UUID, previous_owner_id: Optional[UUID], new_owner_id: Optional[UUID]) -> int:
    """For the assignment paths (SDR or AE slot changes). Unassigning leaves things where they are. Caller commits."""
    if not previous_owner_id or not new_owner_id or previous_owner_id == new_owner_id:
        return 0
    return await reassign_open_cadence_tasks(session, contact_id=contact_id, assigned_to_id=new_owner_id, from_user_id=previous_owner_id)
