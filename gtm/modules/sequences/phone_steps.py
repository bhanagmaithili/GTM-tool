"""A step that needs a number to ring or message (a call, WhatsApp, iMessage) and the person's phone (R3.3, Rakesh 20 Nov 2026).

A rep marks a wrong number once (``contacts.phone_status = 'invalid'``). Until then the campaign never read that mark: the next call step was written
anyway and the rep was asked to dial the same dead number again. Now, in a campaign a rep reviews, such a step is skipped for someone with no number or
a number known to be wrong ("no_phone"), and the campaign moves on to its emails and LinkedIn. When a new number arrives (typed in, or found by a lookup)
their latest skipped step comes back, due now. Nothing here looks a number up or spends anything.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, StepRecord
from gtm.modules.sequences.vocabulary import OPEN_RUN, PHONE_TOUCH_KINDS

NEEDS_NUMBER = frozenset({"call", *PHONE_TOUCH_KINDS})
NO_PHONE = "no_phone"
INVALID = "invalid"
NOT_FOUND_NOTE = "Looked up again: no new phone number was found. Their call steps are skipped until someone adds a number; email and LinkedIn carry on."


def dialable(contact: Any) -> bool:
    """A number that hasn't been shown to be wrong."""
    return bool((getattr(contact, "phone", None) or "").strip()) and (getattr(contact, "phone_status", None) or "unknown") != INVALID


async def _fresh(session: AsyncSession, contact_id: uuid.UUID) -> ProspectRecord | None:
    await session.flush()
    return await session.scalar(select(ProspectRecord).where(ProspectRecord.id == contact_id).execution_options(populate_existing=True))


def _open_reviewed(contact_id: uuid.UUID):
    return (select(RunRecord).join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
            .where(EnrollmentRecord.contact_id == contact_id, EnrollmentRecord.status.in_(("active", "paused")), SequenceRecord.reviewed.is_(True), RunRecord.kind.in_(NEEDS_NUMBER)))  # fmt: skip


async def number_gone(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> int:
    """Their number was just marked wrong: every call, WhatsApp or iMessage step still waiting on it, in any rep's campaign, is skipped and that campaign
    moves on. The call that found it out is already logged as done by then. How many were skipped."""
    from gtm.modules.sequences import engine

    tasks = engine.tasks
    await _fresh(session, contact_id)  # the mark is written beside the session's own copy of them, and the campaign reads that copy for its next step
    runs = (await session.scalars(_open_reviewed(contact_id).where(RunRecord.status.in_(OPEN_RUN)).order_by(RunRecord.due_at))).all()
    for run in runs:
        if run.task_id:
            await session.execute(update(tasks).where(tasks.c.id == run.task_id, tasks.c.status == "open").values(status="dismissed", completed_at=now, updated_at=now))
        await engine.advance(session, run, status="skipped", outcome=NO_PHONE, at=now)
    return len(runs)


async def number_found(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> int:
    """They have a number again: in each campaign still running for them, the latest step skipped for want of one comes back, due now, with its card on
    Review & send. One per campaign, never the whole backlog, so nobody is rung three times in a day; later steps are written as they come due."""
    from gtm.modules.outreach import making as outreach_making
    from gtm.modules.sequences import engine, event_merge

    await _fresh(session, contact_id)
    # Their latest step of this kind in each campaign: it comes back only if that one was skipped for want of a number. Once a later call has been written or
    # made, an older skipped one stays skipped, so a second change of number never digs up old calls.
    latest = (await session.scalars(_open_reviewed(contact_id).where(EnrollmentRecord.status == "active").order_by(RunRecord.enrollment_id, RunRecord.step_number.desc()))).all()
    back = 0
    seen: set[uuid.UUID] = set()
    conf = None
    for run in latest:
        if run.enrollment_id in seen:
            continue
        seen.add(run.enrollment_id)
        if run.status != "skipped" or run.outcome != NO_PHONE:
            continue
        enrollment = await session.get(EnrollmentRecord, run.enrollment_id)
        step = await session.get(StepRecord, run.step_id) if run.step_id else None
        contact, account, sender = await engine.person(session, enrollment)
        # Only a step the campaign has already gone past: one at or after where it stands is written by the campaign itself when it comes due.
        if step is None or contact is None or not dialable(contact) or run.step_number >= (enrollment.current_step or 0):
            continue
        conf = conf or await engine.settings(session)
        run.status, run.outcome, run.done_at, run.due_at, run.updated_at = "waiting", None, None, now, now
        if step.kind not in outreach_making.NO_TASK_KINDS:
            run.task_id = await engine.task_for(session, enrollment, step, run, now)
        if step.kind in outreach_making.DRAFT_KINDS:
            session.add(outreach_making.blank_draft(enrollment, run, step, contact.id, contact.company_id, thread=None, values=await event_merge.fill(session, enrollment, engine.merge_values(contact, account, sender)), conf=conf, now=now))
        back += 1
    return back


async def still_no_number(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> bool:
    """A lookup was asked for a number and came back without one: say so on their timeline, once per lookup, and close the rep's "find a new number" task,
    so nobody is asked again for what the providers don't have. Their call steps stay skipped; a number typed in later brings the latest one back."""
    from gtm.modules.outreach import system_tasks
    from gtm.modules.prospects.vocabulary import new_number_key
    from gtm.modules.sequences.enroll import _activities

    contact = await _fresh(session, contact_id)
    if contact is None or dialable(contact):
        return False
    await session.execute(_activities.insert().values(id=uuid.uuid4(), type="note", source="system", content=NOT_FOUND_NOTE, created_at=now, contact_id=contact_id))
    await system_tasks.close(session, now=now, status="dismissed", system_key=new_number_key(contact_id))
    return True
