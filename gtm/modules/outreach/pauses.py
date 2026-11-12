"""A rep pausing a campaign by hand (spec 30): always with a reason and a comment, nothing goes on any channel until they resume, and resuming writes the held drafts again."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.outreach.schemas import PauseAllResult, PauseBody, PauseView, ResumeBody
from gtm.modules.outreach.vocabulary import PAUSE_REASONS, REPLY_CHANNELS, RESUME_ACTION, WRITTEN_CHANNELS
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.actions import enrollment_for
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, StepRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

HOLD = "manual_pause"
_p = CampaignPauseRecord
_d = OutreachDraftRecord
_e = EnrollmentRecord
_ACTIVITY = text("INSERT INTO activities (id, type, source, contact_id, deal_id, content, created_by_id, metadata, created_at) VALUES (:id, 'note', 'campaign', :contact, :deal, :content, :by, CAST(:metadata AS jsonb), :at)")


async def _log(session: AsyncSession, row: CampaignPauseRecord, by: uuid.UUID | None, content: str, event: str, now: datetime) -> None:
    """On the contact's timeline, and through the deal on the account's."""
    await session.execute(_ACTIVITY, {"id": uuid.uuid4(), "contact": row.contact_id, "deal": row.deal_id, "content": content, "by": by, "metadata": json.dumps({"event": event, "reason": row.reason, "pause_id": str(row.id)}), "at": now})


async def _deal_of(session: AsyncSession, company_id: uuid.UUID | None) -> uuid.UUID | None:
    if company_id is None:
        return None
    return await session.scalar(select(DealRecord.id).where(DealRecord.company_id == company_id, DealRecord.deleted_at.is_(None)).order_by(DealRecord.updated_at.desc().nulls_last()).limit(1))


async def _side_effects(session: AsyncSession, contact: ProspectRecord, reason: str, comment: str, now: datetime) -> None:
    if reason == "do_not_contact":
        contact.do_not_contact, contact.do_not_contact_reason, contact.do_not_contact_at = True, comment, now
    elif reason == "contact_left_company" and contact.company_id is not None and queueing.automatic_allowed():
        slot = await queueing.usable_slot(session, "replace")
        if slot is not None:
            section = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.company_id == contact.company_id).limit(1))
            await queueing.queue_run(session, slot, contact.company_id, "replace", now, section=section, contact_id=contact.id)


def review_of(actor: Actor) -> str:
    """A rep's own Pause goes to Annie's review. An admin's or the Head of Sales' is approved by themselves (4 Nov 2026)."""
    return "approved" if actor.is_admin else "pending"


async def pause_enrollment(session: AsyncSession, actor: Actor, enrollment: EnrollmentRecord, body: PauseBody, now: datetime, *, review: bool = False, scope: str = "person", batch_id: uuid.UUID | None = None) -> CampaignPauseRecord:
    """With ``review``, it's a person's own Pause click, and waits for Annie's review while it stays paused."""
    contact = await session.get(ProspectRecord, enrollment.contact_id)
    comment = body.comment.strip()
    row = _p(id=uuid.uuid4(), enrollment_id=enrollment.id, contact_id=enrollment.contact_id, account_company_id=contact.company_id if contact else None, deal_id=await _deal_of(session, contact.company_id if contact else None), rep_user_id=actor.user_id, reason=body.reason, comment=comment, resume_on=body.resume_on, created_at=now, scope=scope, batch_id=batch_id)
    if review:
        row.review_status = review_of(actor)
        if row.review_status == "approved":
            row.reviewed_by, row.reviewed_at, row.review_note = actor.user_id, now, "Approved by themselves."
    session.add(row)
    await engine.pause(session, enrollment, until=None, reason=f"{PAUSE_REASONS[body.reason]}: {comment}"[:500])
    # A send a worker has already taken can't be called back, as with cancelling an approved draft. An answer to their reply isn't a campaign step, and stays the rep's to send.
    await session.execute(
        update(_d).where(_d.enrollment_id == enrollment.id, _d.status.in_(("draft", "approved", "scheduled")), _d.claimed_at.is_(None), _d.channel.not_in(REPLY_CHANNELS))
        .values(status="held", hold_reason=HOLD, scheduled_for=None, capacity_wait=False, send_note=None, updated_at=now)
    )  # fmt: skip
    if contact is not None:
        await _side_effects(session, contact, body.reason, comment, now)
        await _log(session, row, actor.user_id, f"Campaign paused by {actor.name}: {PAUSE_REASONS[body.reason]} - {comment}", "campaign_paused", now)
        if body.resume_on:
            await system_tasks.add(
                session, action=RESUME_ACTION, title=f"Resume campaign for {contact.name}?", description=f"You paused it: {comment}", entity_type="contact", entity_id=contact.id, assigned_to=actor.user_id,
                payload={"pause_id": str(row.id)}, system_key=f"campaign_resume:{row.id}", now=now, enrollment_id=enrollment.id, due_at=datetime(body.resume_on.year, body.resume_on.month, body.resume_on.day),
            )  # fmt: skip
    return row


async def _reviewed(session: AsyncSession, enrollment: EnrollmentRecord) -> bool:
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    return bool(sequence and sequence.reviewed)


async def pause_one(session: AsyncSession, actor: Actor, enrollment_id: uuid.UUID, body: PauseBody, now: datetime) -> PauseView:
    enrollment = await enrollment_for(session, actor, enrollment_id)
    if enrollment.status != "active" or not await _reviewed(session, enrollment):
        raise Unprocessable("Only a running campaign can be paused.")
    row = await pause_enrollment(session, actor, enrollment, body, now, review=True, batch_id=uuid.uuid4())
    await session.commit()
    return (await _views(session, [row]))[0]


async def pause_account(session: AsyncSession, actor: Actor, company_id: uuid.UUID, body: PauseBody, now: datetime) -> PauseAllResult:
    """Every running campaign on the account the rep's allowed to pause. One they aren't is left, and counted."""
    if await session.get(AccountRecord, company_id) is None:
        raise NotFound("That account isn't in the CRM.")
    result = await pause_at(session, actor, company_id, body, now)
    await session.commit()
    return result


async def pause_at(session: AsyncSession, actor: Actor, company_id: uuid.UUID, body: PauseBody, now: datetime, *, batch_id: uuid.UUID | None = None) -> PauseAllResult:
    """pause_account without the commit, for pausing several accounts in one go. One Pause, one item for Annie to review."""
    batch_id = batch_id or uuid.uuid4()
    enrollments = (await session.scalars(
        select(_e).join(ProspectRecord, ProspectRecord.id == _e.contact_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).where(ProspectRecord.company_id == company_id, _e.status == "active", SequenceRecord.reviewed.is_(True))
    )).all()  # fmt: skip
    paused = skipped = 0
    for enrollment in enrollments:
        try:
            await enrollment_for(session, actor, enrollment.id)
        except Forbidden:
            skipped += 1
            continue
        await pause_enrollment(session, actor, enrollment, body, now, review=True, scope="account", batch_id=batch_id)
        paused += 1
    return PauseAllResult(paused=paused, skipped=skipped)


async def _open_pause(session: AsyncSession, actor: Actor, pause_id: uuid.UUID) -> tuple[CampaignPauseRecord, EnrollmentRecord]:
    row = await session.get(_p, pause_id, with_for_update=True)
    if row is None or row.resumed_at is not None:
        raise NotFound("That campaign isn't paused any more.")
    return row, await enrollment_for(session, actor, row.enrollment_id)


async def write_again(session: AsyncSession, enrollment_id: uuid.UUID, now: datetime, *, hold: str = HOLD) -> None:
    """What was held goes back to be written with the latest context: the reply, the pause comment, new signals (spec 30.4). A step with its own fixed words keeps them."""
    held = (await session.execute(
        select(_d, StepRecord.ai_draft).outerjoin(RunRecord, RunRecord.id == _d.run_id).outerjoin(StepRecord, StepRecord.id == RunRecord.step_id).where(_d.enrollment_id == enrollment_id, _d.status == "held", _d.hold_reason == hold)
    )).all()  # fmt: skip
    for draft, written_by_agent in held:
        draft.status, draft.hold_reason, draft.approved_by, draft.approved_at, draft.opened_at, draft.updated_at = "draft", None, None, None, None, now
        if draft.channel in WRITTEN_CHANNELS and written_by_agent is not False:
            draft.subject, draft.body, draft.generated_body, draft.generated_at, draft.edited, draft.edit_distance, draft.drafting_run_id, draft.error = None, None, None, None, False, None, None, None


async def resume(session: AsyncSession, actor: Actor, pause_id: uuid.UUID, body: ResumeBody, now: datetime) -> PauseView:
    row, enrollment = await _open_pause(session, actor, pause_id)
    comment = body.comment.strip()
    await engine.resume(session, enrollment, await engine.settings(session))
    row.resumed_at, row.resumed_by, row.resume_comment = now, actor.user_id, comment
    if row.review_status == "pending":
        row.review_status = "withdrawn"  # The rep took it back before Annie looked.
    # If something's come up meanwhile that stops them, like an opt-out, the campaign's ended rather than resumed.
    if enrollment.status == "active":
        await write_again(session, enrollment.id, now)
    await _log(session, row, actor.user_id, f"Campaign resumed by {actor.name}: {comment}", "campaign_resumed", now)
    await system_tasks.close(session, now=now, status="completed", system_key=f"campaign_resume:{row.id}")
    await session.commit()
    return (await _views(session, [row]))[0]


async def keep_paused(session: AsyncSession, actor: Actor, pause_id: uuid.UUID, on: date | None, now: datetime) -> PauseView:
    """The resume date came, and they'd rather wait. Another date means another prompt."""
    row, enrollment = await _open_pause(session, actor, pause_id)
    await system_tasks.close(session, now=now, status="dismissed", system_key=f"campaign_resume:{row.id}")
    row.resume_on = on
    if on is not None:
        contact = await session.get(ProspectRecord, row.contact_id)
        await session.execute(text("DELETE FROM tasks WHERE system_key = :key AND status <> 'open'"), {"key": f"campaign_resume:{row.id}"})
        await system_tasks.add(
            session, action=RESUME_ACTION, title=f"Resume campaign for {contact.name if contact else 'them'}?", description=f"You paused it: {row.comment}", entity_type="contact", entity_id=row.contact_id, assigned_to=actor.user_id,
            payload={"pause_id": str(row.id)}, system_key=f"campaign_resume:{row.id}", now=now, enrollment_id=enrollment.id, due_at=datetime(on.year, on.month, on.day),
        )  # fmt: skip
    await session.commit()
    return (await _views(session, [row]))[0]


async def _views(session: AsyncSession, rows: list[CampaignPauseRecord]) -> list[PauseView]:
    contacts = {person.id: person for person in (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_({row.contact_id for row in rows})))).all()} if rows else {}
    companies = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_({row.account_company_id for row in rows if row.account_company_id})))).all()) if rows else {}
    people = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({row.rep_user_id for row in rows if row.rep_user_id})))).all()) if rows else {}
    return [PauseView(
        id=row.id, enrollment_id=row.enrollment_id, contact_id=row.contact_id, contact_name=contacts[row.contact_id].name if row.contact_id in contacts else "", company_id=row.account_company_id, company_name=companies.get(row.account_company_id), rep_name=people.get(row.rep_user_id),
        reason=row.reason, reason_label=PAUSE_REASONS.get(row.reason, row.reason), comment=row.comment, resume_on=row.resume_on, created_at=row.created_at, resumed_at=row.resumed_at, resume_comment=row.resume_comment,
        review_status=row.review_status, review_note=row.review_note, scope=row.scope or "person",
    ) for row in rows]  # fmt: skip


async def list_for(session: AsyncSession, *, contact_id: uuid.UUID | None = None, company_id: uuid.UUID | None = None) -> list[PauseView]:
    query = select(_p).order_by(_p.created_at.desc()).limit(100)
    query = query.where(_p.contact_id == contact_id) if contact_id else query.where(_p.account_company_id == company_id)
    return await _views(session, list((await session.scalars(query)).all()))


async def open_for_rep(session: AsyncSession, rep_id: uuid.UUID) -> list[PauseView]:
    rows = (await session.scalars(select(_p).join(_e, _e.id == _p.enrollment_id).where(_p.resumed_at.is_(None), _e.sender_id == rep_id, workspace.mine(_e.workspace), _e.status == "paused").order_by(_p.created_at.desc()))).all()
    return await _views(session, list(rows))
