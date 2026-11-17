"""Adding people to a sequence: the checks first, then each person on the live version, sending as the right person.

A person starts on step 1 straight away (inside their sending hours); added together, each next person can start a
few business days after the one before. Enrolled as an account, they share a group: a reply from one pauses the rest.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy import String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import capacity
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules, timing
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord, StepRecord
from gtm.modules.sequences.schemas import EnrollCheck, EnrollIn, EnrollResult, LeftOut
from gtm.modules.sequences.service import closed_to_new, get
from gtm.platform import access_log
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable

_activities = table("activities", column("id", UUID), column("type", String), column("source", String), column("content", Text), column("created_at"), column("created_by_id", UUID), column("contact_id", UUID))


async def _sends_email(session: AsyncSession, version_id: uuid.UUID | None) -> bool:
    if version_id is None:
        return False
    return await session.scalar(select(StepRecord.id).where(StepRecord.version_id == version_id, StepRecord.kind.in_(("email", "instantly"))).limit(1)) is not None


async def closed_to_new_people(session: AsyncSession, sequence: SequenceRecord) -> bool:
    steps = (await session.execute(select(StepRecord.kind, StepRecord.email_mode).where(StepRecord.version_id == sequence.current_version_id))).all()
    return closed_to_new(sequence, [(kind, mode) for kind, mode in steps])


async def check(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, prospect_ids: list[uuid.UUID],
                send_as: str | None = None, everyone: bool = False, overriding: Collection[uuid.UUID] = ()) -> list[EnrollCheck]:  # fmt: skip
    sequence = await get(session, actor, sequence_id)
    conf = await engine.settings(session)
    # A reviewed campaign skips the email steps of someone with no good address, and works them on the other channels.
    emails = not sequence.reviewed and await _sends_email(session, sequence.current_version_id)
    found = await rules.checks(session, actor_id=actor.user_id, is_admin=actor.is_admin, prospect_ids=list(dict.fromkeys(prospect_ids)),
                               emails=emails, settings=conf, send_as=send_as, reviewed=sequence.reviewed, everyone=everyone, role=actor.role, overriding=overriding)  # fmt: skip
    return [EnrollCheck(prospect_id=c.prospect_id, name=c.name, ok=c.ok, reason=c.reason, note=c.note, blockers=c.blockers, also=c.also,
                        can_override=c.can_override and not actor.impersonated_by, overridden=c.overridden) for c in found]  # fmt: skip


async def left_out(session: AsyncSession, prospect_ids: list[uuid.UUID]) -> list[LeftOut]:
    """Who can never join any sequence (rules.never), before one is picked: a finance title, or an account that's gone."""
    rows = (await session.execute(select(ProspectRecord, AccountRecord).outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id).where(ProspectRecord.id.in_(prospect_ids)))).all()
    return [LeftOut(prospect_id=contact.id, name=" ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "Prospect", reason=reason) for contact, account in rows if (reason := rules.never(contact, account))]


async def _record_override(session: AsyncSession, actor: Actor, sequence: SequenceRecord, enrollment: EnrollmentRecord, item: EnrollCheck, why: str) -> None:
    """Who let them past which blocker, and why: on their timeline, and in the access log."""
    await session.execute(_activities.insert().values(
        id=uuid.uuid4(), type=rules.OVERRIDE, source="manual", content=f"Added to “{sequence.name}”. Held back because: {item.overridden} Why: {why}",
        created_at=engine.now_utc(), created_by_id=actor.user_id, contact_id=enrollment.contact_id,
    ))  # fmt: skip
    await access_log.record(session, actor_id=actor.user_id, action=rules.OVERRIDE, summary=f"Added {item.name} to {sequence.name} past a blocker: {item.overridden} Why: {why}",
                            target_type="enrollment", target_id=enrollment.id,
                            detail={"prospect_id": str(item.prospect_id), "sequence_id": str(sequence.id), "blockers": item.blockers, "held_back_by": item.overridden, "reason": why})  # fmt: skip


async def begin(session: AsyncSession, sequence: SequenceRecord, contact: ProspectRecord, account: AccountRecord | None, *, by: uuid.UUID, sender: uuid.UUID | None, conf: dict,
                group: uuid.UUID | None = None, moved_from: uuid.UUID | None = None) -> EnrollmentRecord:  # fmt: skip
    """One person onto the live version, before their first step is scheduled. Raises IntegrityError when this sender already has them in a campaign."""
    now = engine.now_utc()
    # Follow-ups go first: when a rep's day is full, new people wait for room rather than crowd them out.
    waits = sequence.reviewed and await capacity.room_today(session, sender, conf, now) <= 0
    enrollment = EnrollmentRecord(id=uuid.uuid4(), contact_id=contact.id, sequence_id=sequence.id, workspace=sequence.workspace, version_id=sequence.current_version_id,
                                  enrolled_by=by, sender_id=sender, enrolled_at=now, current_step=0, status="queued" if waits else "active", group_id=group,
                                  moved_from_enrollment_id=moved_from, timezone=(capacity.timezone_for(contact, account) if sequence.reviewed else contact.timezone) or None)  # fmt: skip
    async with session.begin_nested():
        session.add(enrollment)
        await session.flush()
    return enrollment


async def enroll(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: EnrollIn, *, automatic: bool = False) -> EnrollResult:
    """``automatic`` is for callers that enrol people without a rep choosing them one by one (an event's follow-up): only a REVIEWED sequence is allowed, so every email waits for a person's approval."""
    if actor.impersonated_by:
        raise Unprocessable("You're viewing as someone else; switch back to add people.")
    sequence = await get(session, actor, sequence_id)
    if sequence.status != "active" or sequence.current_version_id is None:
        raise Unprocessable("Publish the sequence (and set it live) before adding people.")
    if automatic and not sequence.reviewed:
        raise Unprocessable("Only a reviewed sequence can be started automatically: every email must wait for a person's approval.")
    if await closed_to_new_people(session, sequence):
        raise Unprocessable("This sequence sends on its own, so nobody new can join it. Copy it to make a reviewed one.")
    conf = await engine.settings(session)
    why = {override.prospect_id: override.reason for override in body.overrides}
    results = await check(session, actor, sequence_id, body.prospect_ids, body.send_as, body.everyone, why)
    ready = [r for r in results if r.ok]
    if not ready and results and all(r.reason in (rules.OWN_MAILBOX, rules.OWN_MAILBOX_OWNED) for r in results):
        raise Unprocessable(results[0].reason)  # plain 422: never an email from an admin's own mailbox for someone they don't work
    group = uuid.uuid4() if body.as_account and len(ready) > 1 else None
    start = (body.start_at.replace(tzinfo=None) if body.start_at and body.start_at.tzinfo is None
             else body.start_at.astimezone(timing.UTC).replace(tzinfo=None) if body.start_at else engine.now_utc())  # fmt: skip
    start = max(start, engine.now_utc())
    enrolled = queued = 0
    skipped = [r for r in results if not r.ok]
    for position, item in enumerate(ready):
        contact = await session.get(ProspectRecord, item.prospect_id)
        account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
        sender = rules.sender_for(actor.user_id, actor.is_admin, body.send_as, *await rules.owners_here(session, contact, account))
        try:
            enrollment = await begin(session, sequence, contact, account, by=actor.user_id, sender=sender, conf=conf, group=group)
        except IntegrityError:
            skipped.append(EnrollCheck(prospect_id=item.prospect_id, name=item.name, ok=False, reason="Already in a sequence."))
            continue
        waits = enrollment.status == "queued"
        if item.overridden:
            await _record_override(session, actor, sequence, enrollment, item, why[item.prospect_id])
        if waits:
            queued += 1
            continue
        base = start
        if body.stagger_days and position:
            tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
            window = engine.window_of(conf, sequence, enrollment.timezone)
            base = timing.due_after(start, body.stagger_days * position, "business_days", tz, window)
        await engine.schedule_next(session, enrollment, after=0, base=base, conf=conf)
        enrolled += 1
    await session.commit()
    if enrolled or queued:  # people with no phone, LinkedIn or email: tell the admins, once a day for this campaign
        from gtm.modules.prospect_runs import missing_notice

        await missing_notice.after_enroll(session, sequence.id, engine.now_utc())
    return EnrollResult(enrolled=enrolled, queued=queued, skipped=skipped)

