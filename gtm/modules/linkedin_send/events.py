"""What Watchtower read on LinkedIn (spec 36.1): an accepted invitation makes the next message due, and a reply stops the campaign and starts the reply agent."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send.models import LinkedInSendEventRecord
from gtm.modules.linkedin_send.vocabulary import ACCEPTED, REPLY, WITHDRAWN
from gtm.modules.outreach import linkedin_rules, linkedin_touch, making, replies
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, inbound
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.watchtower.matching import contacts_by_person, person_key, when
from gtm.platform.identity import UserRecord

_e = EnrollmentRecord
_ACCEPTED_FROM = ("none", "sent", "inmail")


async def _is_new(session: AsyncSession, rep_id: uuid.UUID, external_id: str, kind: str, contact_id: uuid.UUID | None, url: str | None, at: datetime) -> bool:
    inserted = await session.execute(
        insert(LinkedInSendEventRecord).values(id=uuid.uuid4(), rep_user_id=rep_id, external_id=external_id[:255], type=kind, contact_id=contact_id, linkedin_url=url, at=at, created_at=at).on_conflict_do_nothing(index_elements=["rep_user_id", "external_id"]).returning(LinkedInSendEventRecord.id)
    )  # fmt: skip
    return inserted.first() is not None


async def _next_message_due(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, now: datetime) -> bool:
    """The earliest message step that was waiting on this acceptance comes back, due now, on Review & send. The rep still approves it."""
    enrollments = (await session.scalars(select(_e).where(_e.contact_id == contact.id, _e.sender_id == rep_id, _e.status == "active"))).all()
    for enrollment in enrollments:
        run = await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status == "skipped", RunRecord.outcome == linkedin_rules.WAITING_ACCEPT).order_by(RunRecord.step_number).limit(1))
        step = await session.get(StepRecord, run.step_id) if run is not None and run.step_id else None
        if run is None or step is None:
            continue
        run.status, run.outcome, run.done_at, run.due_at, run.updated_at = "waiting", None, None, now, now
        account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
        sender = await session.get(UserRecord, rep_id)
        session.add(making.blank_draft(enrollment, run, step, contact.id, contact.company_id, thread=None, values=engine.merge_values(contact, account, sender), conf=await engine.settings(session), now=now))
        return True
    return False


async def _accepted(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, at: datetime, now: datetime) -> None:
    """Their move rather than ours, so it isn't logged as a touch: it would read as the rep chasing them."""
    await linkedin_touch.set_link(session, contact.id, rep_id, "connected", at)
    if (contact.linkedin_status or "none") in _ACCEPTED_FROM:
        contact.linkedin_status = "accepted"
    await _next_message_due(session, contact, rep_id, now)


async def _reply(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, external_id: str, words: str | None, at: datetime, now: datetime) -> None:
    await linkedin_touch.set_link(session, contact.id, rep_id, "replied", at)
    contact.linkedin_status, contact.linkedin_last_at = "follow_up", at
    # They wrote it, so it isn't credited to the rep, as with an email reply.
    activity_id = await linkedin_touch.log(session, contact.id, None, words, {"event": "reply_received", "event_type": "reply_received", "channel": "linkedin", "via": "watchtower", "external_id": external_id, "rep_user_id": str(rep_id)}, at)
    last = await session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact.id, OutreachDraftRecord.sent_at.is_not(None)).order_by(OutreachDraftRecord.sent_at.desc()).limit(1))
    # With no agent to read it, a reply ends their campaign, as an email reply does.
    if not await replies.received_on_linkedin(session, contact, last, activity_id=activity_id, now=now):
        await inbound.on_reply(session, contact.id, at=now)


async def take_in(session: AsyncSession, rep_id: uuid.UUID, events: list[Any], now: datetime) -> dict[str, int]:
    keys = {person_key(event.linkedin_url) for event in events}
    contacts = await contacts_by_person(session, {key for key in keys if key})
    tally = {"taken": 0, "duplicates": 0, "unmatched": 0}
    for event in events:
        at = when(event.at, now)
        hit = contacts.get(person_key(event.linkedin_url) or "")
        if not await _is_new(session, rep_id, event.external_id, event.type, hit.id if hit else None, event.linkedin_url, at):
            tally["duplicates"] += 1
            continue
        contact = await session.get(ProspectRecord, hit.id) if hit else None
        if contact is None:
            tally["unmatched"] += 1
            continue
        if event.type == ACCEPTED:
            await _accepted(session, contact, rep_id, at, now)
        elif event.type == REPLY:
            await _reply(session, contact, rep_id, event.external_id, event.text, at, now)
        elif event.type == WITHDRAWN:
            await linkedin_touch.set_link(session, contact.id, rep_id, "none", at)
        tally["taken"] += 1
    await session.commit()
    return tally
