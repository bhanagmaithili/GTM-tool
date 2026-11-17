"""LinkedIn steps made as bare manual tasks, from before the writer ran on every LinkedIn step. Each gets its note written: a rep Watchtower sends for works it on Review & send, and anyone else keeps the task and copies the note."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.settings import sending_on
from gtm.modules.outreach import linkedin_rules, making
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, event_merge
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.vocabulary import MANUAL_TASK
from gtm.platform.identity import UserRecord

_t = engine.tasks


async def convert(session: AsyncSession, *, apply: bool, now: datetime) -> Counter[tuple[str, str]]:
    """(rep, what happens) for every open manual LinkedIn task on a running campaign. Changes nothing unless told to apply. Safe to run again, and again once a rep connects Watchtower."""
    rows = (await session.execute(
        select(RunRecord, StepRecord, EnrollmentRecord, ProspectRecord, UserRecord.name, _t.c.id)
        .join(StepRecord, StepRecord.id == RunRecord.step_id).join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id)
        # Tasks from before the run kept its task's id match on the enrollment and the step, as the screens do.
        .join(_t, and_(_t.c.enrollment_id == RunRecord.enrollment_id, _t.c.step_id == RunRecord.step_id))
        .join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id).outerjoin(UserRecord, UserRecord.id == EnrollmentRecord.sender_id)
        .where(_t.c.status == "open", RunRecord.outcome == MANUAL_TASK, StepRecord.kind == "linkedin", EnrollmentRecord.status == "active")
    )).all()  # fmt: skip
    done: Counter[tuple[str, str]] = Counter()
    conf = await engine.settings(session)
    for run, step, enrollment, contact, rep, task_id in rows:
        has_draft = await session.scalar(select(OutreachDraftRecord.id).where(OutreachDraftRecord.run_id == run.id).limit(1)) is not None
        on = await sending_on(session, enrollment.sender_id)
        outcome = await linkedin_rules.decide(session, step, contact.id, enrollment.sender_id, logged_status=contact.linkedin_status) if on else linkedin_rules.MANUAL
        if outcome == linkedin_rules.MANUAL and has_draft:
            done[(rep or "No rep", "already has its note, task stays")] += 1
            continue
        done[(rep or "No rep", {linkedin_rules.MANUAL: "note written, task stays", linkedin_rules.DRAFT: "moves to Review & send"}.get(outcome, f"task closes: {outcome}"))] += 1
        if not apply:
            continue
        if outcome in (linkedin_rules.MANUAL, linkedin_rules.DRAFT) and not has_draft:
            _, account, sender = await engine.person(session, enrollment)
            session.add(making.blank_draft(enrollment, run, step, contact.id, contact.company_id, thread=None, values=await event_merge.fill(session, enrollment, engine.merge_values(contact, account, sender)), conf=conf, now=now))
        if outcome == linkedin_rules.MANUAL:
            # So doing either the task or the note closes the other.
            run.task_id, run.updated_at = task_id, now
            continue
        await session.execute(update(_t).where(_t.c.id == task_id).values(status="dismissed", completed_at=now, updated_at=now))
        run.task_id, run.updated_at = None, now
        if outcome == linkedin_rules.DRAFT:
            run.status, run.outcome, run.done_at, run.due_at = "waiting", None, None, now
        else:
            run.outcome = outcome
    await session.flush()
    return done
