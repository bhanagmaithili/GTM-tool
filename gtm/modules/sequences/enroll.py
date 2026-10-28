"""Adding people to a sequence: the checks first, then each person on the live version, sending as the right person.

Enrolled one at a time, a person starts on step 1 straight away (inside their sending hours). Enrolled as an
account, they share a group: each next person can start a few business days later, and a reply from one pauses the rest.
"""
from __future__ import annotations

import uuid
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules, timing
from gtm.modules.sequences.models import EnrollmentRecord, StepRecord
from gtm.modules.sequences.schemas import EnrollCheck, EnrollIn, EnrollResult
from gtm.modules.sequences.service import get
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable


async def _sends_email(session: AsyncSession, version_id: uuid.UUID | None) -> bool:
    if version_id is None:
        return False
    return await session.scalar(select(StepRecord.id).where(StepRecord.version_id == version_id, StepRecord.kind.in_(("email", "instantly"))).limit(1)) is not None


async def check(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, prospect_ids: list[uuid.UUID]) -> list[EnrollCheck]:
    sequence = await get(session, actor, sequence_id)
    conf = await engine.settings(session)
    found = await rules.checks(session, actor_id=actor.user_id, is_admin=actor.is_admin, prospect_ids=list(dict.fromkeys(prospect_ids)),
                               emails=await _sends_email(session, sequence.current_version_id), settings=conf)  # fmt: skip
    return [EnrollCheck(prospect_id=c.prospect_id, name=c.name, ok=c.ok, reason=c.reason) for c in found]


async def enroll(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: EnrollIn) -> EnrollResult:
    if actor.impersonated_by:
        raise Unprocessable("You're viewing as someone else; switch back to add people.")
    sequence = await get(session, actor, sequence_id)
    if sequence.status != "active" or sequence.current_version_id is None:
        raise Unprocessable("Publish the sequence (and set it live) before adding people.")
    conf = await engine.settings(session)
    results = await check(session, actor, sequence_id, body.prospect_ids)
    ready = [r for r in results if r.ok]
    group = uuid.uuid4() if body.as_account and len(ready) > 1 else None
    start = (body.start_at.replace(tzinfo=None) if body.start_at and body.start_at.tzinfo is None
             else body.start_at.astimezone(timing.UTC).replace(tzinfo=None) if body.start_at else engine.now_utc())  # fmt: skip
    start = max(start, engine.now_utc())
    enrolled = 0
    skipped = [r for r in results if not r.ok]
    for position, item in enumerate(ready):
        contact = await session.get(ProspectRecord, item.prospect_id)
        account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
        # An admin adding someone else's people sends from their SDR or AE unless they chose their own mailbox,
        # so replies and the call and LinkedIn tasks reach whoever works the prospect.
        owners = rules.owners_of(contact, account)
        sender = actor.user_id
        if body.send_as == "owner" or (body.send_as is None and actor.is_admin and actor.user_id not in owners):
            sender = next(iter(owners), actor.user_id)
        enrollment = EnrollmentRecord(id=uuid.uuid4(), contact_id=contact.id, sequence_id=sequence.id, version_id=sequence.current_version_id,
                                      enrolled_by=actor.user_id, sender_id=sender, enrolled_at=engine.now_utc(), current_step=0, status="active",
                                      group_id=group, timezone=contact.timezone or None)  # fmt: skip
        try:
            async with session.begin_nested():
                session.add(enrollment)
                await session.flush()
        except IntegrityError:
            skipped.append(EnrollCheck(prospect_id=item.prospect_id, name=item.name, ok=False, reason="Already in a sequence."))
            continue
        base = start
        if group and body.stagger_days and position:
            tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
            window = timing.window_for(conf, sequence.settings, enrollment.timezone)
            base = timing.due_after(start, body.stagger_days * position, "business_days", tz, window)
        await engine.schedule_next(session, enrollment, after=0, base=base, conf=conf)
        enrolled += 1
    await session.commit()
    return EnrollResult(enrolled=enrolled, skipped=skipped)

