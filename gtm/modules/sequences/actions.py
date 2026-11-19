"""What a rep does to one person's sequence: pause, resume, take out, mark the reply's tone, and for one step
edit the email, send it, skip it or try again."""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.outreach import message_check
from gtm.modules.sequences import engine, removal, rules
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollmentView, RunEdit
from gtm.modules.sequences.views import enrollment_view
from gtm.modules.sequences.vocabulary import REPLY_TONES
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable


async def enrollment_for(session: AsyncSession, actor: Actor, enrollment_id: uuid.UUID) -> EnrollmentRecord:
    """Admins, whoever sends it, whoever enrolled them, or the prospect's or account's AE or SDR."""
    enrollment = await session.get(EnrollmentRecord, enrollment_id)
    if enrollment is None:
        raise NotFound("No such enrollment.")
    if actor.impersonated_by:
        raise Forbidden("You're viewing as someone else; switch back to change their sequence.")
    contact = await session.get(ProspectRecord, enrollment.contact_id)
    account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
    if not (actor.user_id in (enrollment.sender_id, enrollment.enrolled_by) or (contact and rules.may_enroll(actor.user_id, actor.is_admin, *await rules.owners_here(session, contact, account)))):
        raise Forbidden("Only their AE or SDR, whoever sends it, or an admin changes this sequence.")
    return enrollment


async def run_for(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> tuple[RunRecord, EnrollmentRecord]:
    run = await session.get(RunRecord, run_id)
    if run is None:
        raise NotFound("No such step.")
    return run, await enrollment_for(session, actor, run.enrollment_id)


async def _not_reviewed(session: AsyncSession, enrollment: EnrollmentRecord) -> None:
    """A reviewed campaign's words go through Review & send, so nothing here can send around it."""
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    if sequence is not None and sequence.reviewed:
        raise Unprocessable("This campaign's steps are checked and sent from Review & send.")


async def _done(session: AsyncSession, enrollment: EnrollmentRecord) -> EnrollmentView:
    await session.commit()
    await session.refresh(enrollment)
    return await enrollment_view(session, enrollment)


async def _refuse_if_reviewed(session: AsyncSession, enrollment: EnrollmentRecord, words: str) -> None:
    """A reviewed campaign needs someone to say why (spec 30.2)."""
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    if sequence is not None and sequence.reviewed:
        raise Unprocessable(words)


async def pause(session: AsyncSession, actor: Actor, enrollment_id: uuid.UUID) -> EnrollmentView:
    enrollment = await enrollment_for(session, actor, enrollment_id)
    await _refuse_if_reviewed(session, enrollment, "Pausing a campaign needs a reason and a comment. Use Pause campaign.")
    await engine.pause(session, enrollment, until=None, reason=f"Paused by {actor.name}")
    return await _done(session, enrollment)


async def resume(session: AsyncSession, actor: Actor, enrollment_id: uuid.UUID) -> EnrollmentView:
    enrollment = await enrollment_for(session, actor, enrollment_id)
    await _refuse_if_reviewed(session, enrollment, "Resuming a campaign needs a comment. Use Resume on the campaign.")
    await engine.resume(session, enrollment, await engine.settings(session))
    return await _done(session, enrollment)


async def remove(session: AsyncSession, actor: Actor, enrollment_id: uuid.UUID) -> EnrollmentView:
    """Only whoever added them, the rep it sends as, or an admin (removal.py, 20 Nov 2026): a teammate on the account adds them to their own sequence instead."""
    enrollment = await enrollment_for(session, actor, enrollment_id)
    if not removal.may_remove(actor, enrollment):
        raise Forbidden((await removal.refusals(session, [enrollment]))[enrollment.id])
    await engine.end(session, enrollment, "removed")
    return await _done(session, enrollment)


async def tone(session: AsyncSession, actor: Actor, enrollment_id: uuid.UUID, value: str | None) -> EnrollmentView:
    if value is not None and value not in REPLY_TONES:
        raise Unprocessable("A reply is positive, neutral or not interested.")
    enrollment = await enrollment_for(session, actor, enrollment_id)
    enrollment.reply_tone = value
    return await _done(session, enrollment)


async def edit(session: AsyncSession, actor: Actor, run_id: uuid.UUID, body: RunEdit) -> EnrollmentView:
    """Change one person's email before it goes: it's theirs from now on (the step's own words stay for everyone else)."""
    run, enrollment = await run_for(session, actor, run_id)
    await _not_reviewed(session, enrollment)
    if run.kind != "email" or run.status not in ("scheduled", "waiting", "attention"):
        raise Unprocessable("Only an email that hasn't gone yet can change.")
    if not body.body.strip():
        raise Unprocessable("The email can't be empty.")
    run.subject, run.body = (body.subject or "").strip() or None, body.body.strip()
    if run.status == "attention":
        run.status, run.attention = "waiting" if run.task_id else "scheduled", None
    return await _done(session, enrollment)


async def send(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> EnrollmentView:
    """Approve an email to go now: it leaves within a minute, through the same checks as every send."""
    run, enrollment = await run_for(session, actor, run_id)
    await _not_reviewed(session, enrollment)
    if run.kind != "email" or run.status not in ("waiting", "attention", "scheduled"):
        raise Unprocessable("This email has already gone or can't be sent.")
    if enrollment.status != "active":
        raise Unprocessable("Resume their sequence first.")
    if run.body and (stops := message_check.check(run.body).stops):
        raise Unprocessable(stops[0])
    run.status, run.due_at, run.attention = "queued", engine.now_utc(), None
    return await _done(session, enrollment)


async def skip(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> EnrollmentView:
    run, enrollment = await run_for(session, actor, run_id)
    if run.status not in ("scheduled", "waiting", "attention", "queued"):
        raise Unprocessable("This step is already over.")
    await engine.skip(session, run)
    return await _done(session, enrollment)


async def retry(session: AsyncSession, actor: Actor, run_id: uuid.UUID) -> EnrollmentView:
    run, enrollment = await run_for(session, actor, run_id)
    await _not_reviewed(session, enrollment)
    if run.status not in ("attention", "failed"):
        raise Unprocessable("Only a step that needs you can be tried again.")
    run.status, run.due_at, run.attention, run.attempts = "scheduled", engine.now_utc(), None, 0
    return await _done(session, enrollment)
