"""What Watchtower read on LinkedIn (spec 36.1): an accepted invitation makes the next message due, and a reply stops the campaign and starts the reply agent."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import intake_log, replies_in
from gtm.modules.linkedin_send.models import LinkedInSendEventRecord
from gtm.modules.linkedin_send.vocabulary import ACCEPTED, REPLY, WITHDRAWN
from gtm.modules.outreach import linkedin_touch, replies
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, inbound
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.watchtower.matching import contacts_by_person, person_key, when

_e = EnrollmentRecord
_ACCEPTED_FROM = ("none", "sent", "inmail")


async def _is_new(session: AsyncSession, rep_id: uuid.UUID, external_id: str, kind: str, contact_id: uuid.UUID | None, url: str | None, at: datetime) -> bool:
    inserted = await session.execute(
        insert(LinkedInSendEventRecord).values(id=uuid.uuid4(), rep_user_id=rep_id, external_id=external_id[:255], type=kind, contact_id=contact_id, linkedin_url=url, at=at, created_at=at).on_conflict_do_nothing(index_elements=["rep_user_id", "external_id"]).returning(LinkedInSendEventRecord.id)
    )  # fmt: skip
    return inserted.first() is not None


async def _next_message_due(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, now: datetime) -> bool:
    """Of each campaign's messages that waited on this acceptance, the earliest comes back due now, on Review & send, and the rest follow one by one as each earlier one ends (engine.advance).
    The rep still approves it."""
    enrollments = (await session.scalars(select(_e).where(_e.contact_id == contact.id, _e.sender_id == rep_id, _e.status == "active"))).all()
    brought = False
    for enrollment in enrollments:
        brought = await engine.bring_back_waiting(session, enrollment, now=now) or brought
    return brought


async def _accepted(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, at: datetime, now: datetime) -> None:
    """Their move rather than ours, so it isn't logged as a touch: it would read as the rep chasing them."""
    await linkedin_touch.set_link(session, contact.id, rep_id, "connected", at)
    if (contact.linkedin_status or "none") in _ACCEPTED_FROM:
        contact.linkedin_status = "accepted"
    await _next_message_due(session, contact, rep_id, now)


async def accepted_by_hand(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> int:
    """Someone set the person's LinkedIn status to accepted by hand. For each rep with a message of theirs waiting on that acceptance, they're
    connected and the waiting messages come back, as when Watchtower reads it. No touch is logged and nothing is counted: it's their move, on a
    person's word. Returns how many reps it reached."""
    from gtm.modules.outreach import linkedin_rules
    from gtm.modules.sequences.models import RunRecord

    contact = await session.get(ProspectRecord, contact_id)
    if contact is None:
        return 0
    reps = (await session.scalars(
        select(_e.sender_id).join(RunRecord, RunRecord.enrollment_id == _e.id)
        .where(_e.contact_id == contact_id, _e.sender_id.is_not(None), _e.status.in_(("active", "paused")), RunRecord.status == "skipped", RunRecord.outcome == linkedin_rules.WAITING_ACCEPT).distinct()
    )).all()  # fmt: skip
    for rep_id in reps:
        await linkedin_touch.set_link(session, contact_id, rep_id, "connected", now, source="manual_log")
        await _next_message_due(session, contact, rep_id, now)
    return len(reps)


async def _reply(session: AsyncSession, contact: ProspectRecord, rep_id: uuid.UUID, external_id: str, words: str | None, at: datetime, now: datetime, *, via: str = "watchtower") -> None:
    await linkedin_touch.set_link(session, contact.id, rep_id, "replied", at)
    contact.linkedin_status, contact.linkedin_last_at = "follow_up", at
    # They wrote it, so it isn't credited to the rep, as with an email reply.
    activity_id = await linkedin_touch.log(session, contact.id, None, words, {"event": "reply_received", "event_type": "reply_received", "channel": "linkedin", "via": via, "external_id": external_id, "rep_user_id": str(rep_id)}, at)
    last = await session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact.id, OutreachDraftRecord.sent_at.is_not(None)).order_by(OutreachDraftRecord.sent_at.desc()).limit(1))
    # With no agent to read it, a reply ends their campaign, as an email reply does.
    if await replies.received_on_linkedin(session, contact, last, activity_id=activity_id, now=now):
        await inbound.mark_replied(session, contact.id, at=now)  # S-1.2: the reply agent only pauses them, so say they replied
    else:
        await inbound.on_reply(session, contact.id, at=now)


async def take_in(session: AsyncSession, rep_id: uuid.UUID, events: list[Any], now: datetime) -> dict[str, int]:
    keys = {person_key(event.linkedin_url) for event in events}
    contacts = await contacts_by_person(session, {key for key in keys if key})
    tally = {"taken": 0, "duplicates": 0, "unmatched": 0}
    logged: list[intake_log.Row] = []
    for event in events:
        at = when(event.at, now)
        hit = contacts.get(person_key(event.linkedin_url) or "")
        payload = {"type": event.type, "address": intake_log.text(event.linkedin_url), "at": intake_log.text(event.at)}  # never the text of a reply
        if not await _is_new(session, rep_id, event.external_id, event.type, hit.id if hit else None, event.linkedin_url, at):
            tally["duplicates"] += 1
            logged.append(intake_log.Row(payload, intake_log.DUPLICATE, "external_id_seen", hit.id if hit else None, event.type))
            continue
        contact = await session.get(ProspectRecord, hit.id) if hit else None
        if contact is None:
            tally["unmatched"] += 1
            logged.append(intake_log.Row(payload, intake_log.DROPPED, "no_such_address", None, event.type))
            continue
        logged.append(intake_log.Row(payload, intake_log.MATCHED, "address", contact.id, event.type))
        if event.type == ACCEPTED:
            await _accepted(session, contact, rep_id, at, now)
        elif event.type == REPLY:
            if await replies_in.already_counted(session, contact.id, event.text, at):  # the Messaging read recorded this reply already: not counted twice
                tally["duplicates"] += 1
                continue
            await _reply(session, contact, rep_id, event.external_id, event.text, at, now)
        elif event.type == WITHDRAWN:
            await linkedin_touch.set_link(session, contact.id, rep_id, "none", at)
        tally["taken"] += 1
    await intake_log.record(session, rep_id, None, "events", logged)
    await session.commit()
    return tally
