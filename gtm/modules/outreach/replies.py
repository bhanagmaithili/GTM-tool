"""A reply to a campaign email (spec 22.5 and 24): the reply agent reads it, and the rep decides what happens. Only an opt-out acts by itself.

Until the rep decides, the campaign waits and its drafts are held, so nothing goes while they think. With no agent to read it, the caller ends
the campaign as it did before the agent existed. A LinkedIn reply comes through Watchtower (spec 36.1) and is handled the same way.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import MailMessage
from gtm.integrations.studio import StudioError
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.faq import service as faq_service
from gtm.modules.outreach import draft_check, pauses, system_tasks, touches
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.schemas import PauseBody, ReplyChoice, ReplyDecision
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import OPEN_DRAFT, OPTED_OUT_ACTION, PAUSE_REASONS, REPLY_ACTIONS, REPLY_CATEGORIES, REPLY_CHANNELS, REPLY_EMAIL, REPLY_HOLD, REPLY_KEY, REPLY_SLOT, REPLY_SLOTS, TASK_SOURCE, TOUCH_OUTCOMES
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospects.commands import PersonFacts, create_prospects
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sales_library import service as sales_library
from gtm.modules.sequences import engine, inbound, timing
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

_d, _e = OutreachDraftRecord, EnrollmentRecord
_THREAD_SHOWN, _EXCERPT, _NOT_SENT = 5, 600, ("draft", "approved", "scheduled")
# What's likely when the agent doesn't say, or says something else.
_LIKELY_ACTION = {"meeting_request": "mark_meeting_booked", "not_now": "reschedule_after", "out_of_office": "reschedule_after", "referral": "create_referral_contact", "wrong_person": "replace_contact"}
_PAUSE_REASON = {"not_now": "replied_not_now", "out_of_office": "replied_not_now", "referral": "referred_to_someone_else", "wrong_person": "wrong_person"}
_COULD_NOT_READ = "The reply agent couldn't read this one, so it's yours to read. Their campaign waits until you decide."


async def _open(session: AsyncSession, contact_id: uuid.UUID) -> list[EnrollmentRecord]:
    return list((await session.scalars(select(_e).where(_e.contact_id == contact_id, _e.status.in_(OPEN_ENROLLMENT)).order_by(_e.enrolled_at.desc()))).all())


async def _waiting(session: AsyncSession, contact_id: uuid.UUID) -> list[EnrollmentRecord]:
    return list((await session.scalars(select(_e).where(_e.contact_id == contact_id, _e.status == "paused", _e.pause_reason == REPLY_HOLD))).all())


async def _colleagues_waiting(session: AsyncSession, contact: ProspectRecord) -> list[EnrollmentRecord]:
    if contact.company_id is None:
        return []
    return list((await session.scalars(
        select(_e).join(ProspectRecord, ProspectRecord.id == _e.contact_id).where(ProspectRecord.company_id == contact.company_id, _e.contact_id != contact.id, _e.status == "paused", _e.pause_reason == inbound.COLLEAGUE_REPLIED)
    )).all())  # fmt: skip


async def _pause_colleagues(session: AsyncSession, enrollment: EnrollmentRecord, contact: ProspectRecord, conf: dict[str, Any]) -> None:
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    scope = ((sequence.settings or {}) if sequence else {}).get("reply_scope") or conf.get("reply_scope")
    together = [_e.group_id == enrollment.group_id] if enrollment.group_id else []
    if scope == "company" and contact.company_id:
        together.append(ProspectRecord.company_id == contact.company_id)
    if not together:
        return
    others = (await session.scalars(select(_e).join(ProspectRecord, ProspectRecord.id == _e.contact_id).where(_e.contact_id != contact.id, _e.status == "active", or_(*together)))).all()
    for other in others:
        await engine.pause(session, other, until=None, reason=inbound.COLLEAGUE_REPLIED)


async def _wait_for_the_rep(session: AsyncSession, contact: ProspectRecord, now: datetime) -> None:
    """Nothing goes until they decide. A campaign they paused by hand stays as they left it, with its own Resume."""
    conf = await engine.settings(session)
    for enrollment in await _open(session, contact.id):
        if enrollment.status == "active":
            await engine.pause(session, enrollment, until=None, reason=REPLY_HOLD)
        elif enrollment.status == "paused" and (enrollment.paused_until is not None or enrollment.pause_reason == inbound.COLLEAGUE_REPLIED):
            # It was waiting for a date, or for someone else's reply. Now it's waiting for this one.
            enrollment.paused_until, enrollment.pause_reason = None, REPLY_HOLD
        else:
            continue
        await session.execute(
            update(_d).where(_d.enrollment_id == enrollment.id, _d.status.in_(_NOT_SENT), _d.claimed_at.is_(None), _d.channel.not_in(REPLY_CHANNELS))
            .values(status="held", hold_reason=REPLY_HOLD, scheduled_for=None, capacity_wait=False, send_note=None, updated_at=now)
        )  # fmt: skip
        await _pause_colleagues(session, enrollment, contact, conf)


async def _enrollment_for(session: AsyncSession, contact_id: uuid.UUID, matched: OutreachDraftRecord | None) -> uuid.UUID | None:
    """The campaign this answers: the one it's in the thread of if that's still going, then whichever is, then the one they last heard from."""
    running = await _open(session, contact_id)
    if matched is not None and any(enrollment.id == matched.enrollment_id for enrollment in running):
        return matched.enrollment_id
    if running:
        return running[0].id
    if matched is not None:
        return matched.enrollment_id
    return await session.scalar(select(_d.enrollment_id).where(_d.contact_id == contact_id, _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(1))


async def reply_slot(session: AsyncSession, enrollment_id: uuid.UUID | None) -> StudioJobSlotRecord | None:
    """The reply agent for the campaign's workspace, once it's on. A partner campaign's replies wait for Partnerships' own
    agent and never go to the sales one (46.7, Rakesh 3 Nov); until it's on, the rep reads them, as with no agent."""
    enrollment = await session.get(EnrollmentRecord, enrollment_id) if enrollment_id else None
    # A workspace with no reply agent of its own (Marketing, for now) gets none: never the Sales one.
    slot_name = REPLY_SLOTS.get(enrollment.workspace if enrollment else "sales")
    slot = await session.get(StudioJobSlotRecord, slot_name) if slot_name else None
    return slot if slot is not None and slot.ready else None


async def received(session: AsyncSession, contact: ProspectRecord, matched: OutreachDraftRecord | None, *, activity_id: uuid.UUID, inbox: OutreachInboxRecord, message: MailMessage, sender: str, now: datetime) -> bool:
    """Start the agent on it. False when nothing can read it, and the caller does what it always did."""
    if not queueing.automatic_allowed():
        return False
    enrollment_id = await _enrollment_for(session, contact.id, matched)
    slot = await reply_slot(session, enrollment_id)
    if enrollment_id is None or slot is None:
        return False
    await _wait_for_the_rep(session, contact, now)
    session.add(StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=None, queued_at=now, counts={}, skipped=[],
        request={
            "contact_id": str(contact.id), "company_id": str(contact.company_id) if contact.company_id else None, "enrollment_id": str(enrollment_id), "activity_id": str(activity_id), "inbox_id": str(inbox.id),
            "thread_id": message.thread_id, "rfc": message.header("message-id") or None, "subject": message.header("subject"), "from": sender, "received_at": now.isoformat(),
        },
    ))  # fmt: skip
    await session.flush()
    return True


async def received_on_linkedin(session: AsyncSession, contact: ProspectRecord, matched: OutreachDraftRecord | None, *, activity_id: uuid.UUID, now: datetime) -> bool:
    """A reply Watchtower read. False when nothing can read it, and the caller ends the campaign."""
    if not queueing.automatic_allowed():
        return False
    enrollment_id = await _enrollment_for(session, contact.id, matched)
    slot = await reply_slot(session, enrollment_id)
    if enrollment_id is None or slot is None:
        return False
    await _wait_for_the_rep(session, contact, now)
    session.add(StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=None, queued_at=now, counts={}, skipped=[],
        request={"channel": "linkedin", "contact_id": str(contact.id), "company_id": str(contact.company_id) if contact.company_id else None, "enrollment_id": str(enrollment_id), "activity_id": str(activity_id), "received_at": now.isoformat()},
    ))  # fmt: skip
    await session.flush()
    return True


async def _text_of(session: AsyncSession, activity_id: uuid.UUID) -> str | None:
    return await session.scalar(text("SELECT content FROM activities WHERE id = :id"), {"id": activity_id})


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    request = run.request or {}
    contact_id = uuid.UUID(request["contact_id"])
    words = await _text_of(session, uuid.UUID(request["activity_id"]))
    if words is None:
        raise StudioError("That reply has gone since this was queued.")
    sent = (await session.scalars(select(_d).where(_d.contact_id == contact_id, _d.sent_at.is_not(None)).order_by(_d.sent_at.desc()).limit(_THREAD_SHOWN))).all()
    channel = request.get("channel") or "email"
    data = {
        "channel": channel, "reply_text": words, "subject": request.get("subject"), "from": request.get("from"), "received_at": f"{request.get('received_at')}Z" if request.get("received_at") else None,
        "thread": [{"subject": draft.subject, "body": draft.body, "sent_at": f"{draft.sent_at.isoformat()}Z"} for draft in reversed(sent)], "context": await context_service.for_contact(session, contact_id, now),
    }  # fmt: skip
    if run.job_slot == REPLY_SLOTS[workspace.PARTNER]:
        data.update(await sales_library.partner_for_run(session))
    data.update(await faq_service.for_reply(session, run.job_slot == REPLY_SLOTS[workspace.PARTNER], words))
    return {"mode": "reply", "channel": channel, "data": json.dumps(data, default=str)}


def _words(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _later_date(value: Any, today: date) -> str | None:
    try:
        found = date.fromisoformat(str(value)[:10])
    except ValueError:
        return None
    return found.isoformat() if found > today else None


def _reading(output: dict[str, Any] | None, today: date) -> dict[str, Any] | None:
    """What the agent said (spec 24.1), or None if it said nothing we can use. A category or action we don't know is treated as ``other``."""
    if not isinstance(output, dict) or (output.get("category") is None and _words(output.get("summary")) is None):
        return None
    category = output["category"] if output.get("category") in REPLY_CATEGORIES else "other"
    action = output.get("suggested_action")
    raw = output.get("referral") if isinstance(output.get("referral"), dict) else {}
    referral = {key: _words(raw.get(key)) for key in ("name", "title", "email", "linkedin_url")}
    return {
        "category": category, "summary": _words(output.get("summary")), "reason": _words(output.get("reason")), "confidence": output.get("confidence") if isinstance(output.get("confidence"), (int, float)) else None,
        "suggested_action": action if action in REPLY_ACTIONS else _LIKELY_ACTION.get(category, "pause_campaign"), "return_date": _later_date(output.get("return_date"), today), "referral": referral if any(referral.values()) else None,
    }  # fmt: skip


async def _note_on_activity(session: AsyncSession, activity_id: Any, values: dict[str, Any]) -> None:
    await session.execute(text("UPDATE activities SET metadata = COALESCE(metadata, '{}'::jsonb) || CAST(:values AS jsonb) WHERE id = :id"), {"id": uuid.UUID(str(activity_id)), "values": json.dumps(values)})


async def _drop_earlier(session: AsyncSession, contact_id: uuid.UUID, now: datetime) -> None:
    """They've written again, so what was waiting answers an out-of-date reply. An answer the rep has already approved stays theirs."""
    await session.execute(
        update(tasks).where(tasks.c.source == TASK_SOURCE, tasks.c.status == "open", tasks.c.entity_id == contact_id, tasks.c.system_key.like(f"{REPLY_KEY}%")).values(status="dismissed", completed_at=now, updated_at=now)
    )  # fmt: skip
    await session.execute(update(_d).where(_d.contact_id == contact_id, _d.channel.in_(REPLY_CHANNELS), _d.status == "draft").values(status="discarded", drafting_run_id=None, updated_at=now))


async def _task(session: AsyncSession, contact: ProspectRecord, enrollment: EnrollmentRecord | None, request: dict[str, Any], *, action: str, title: str, description: str | None, reading: dict[str, Any], now: datetime) -> None:
    # Not tied to the enrollment, as its ending or pausing would take this away before anyone had decided.
    words = await _text_of(session, uuid.UUID(request["activity_id"]))
    await system_tasks.add(
        session, action=action, title=title, description=description, entity_type="contact", entity_id=contact.id, assigned_to=enrollment.sender_id if enrollment else None, system_key=f"{REPLY_KEY}{request['activity_id']}", now=now,
        payload={**reading, "activity_id": request["activity_id"], "received_at": request.get("received_at"), "excerpt": touches.own_words(words)[:_EXCERPT]},
    )  # fmt: skip


async def _could_not_read(session: AsyncSession, contact: ProspectRecord, enrollment: EnrollmentRecord | None, request: dict[str, Any], now: datetime) -> None:
    await _drop_earlier(session, contact.id, now)
    await _task(session, contact, enrollment, request, action="pause_campaign", title=f"{contact.name} replied: read it and decide", description=_COULD_NOT_READ, reading={"category": None, "summary": None, "reason": _COULD_NOT_READ, "suggested_action": "pause_campaign"}, now=now)


async def _opted_out(session: AsyncSession, contact: ProspectRecord, enrollment: EnrollmentRecord | None, request: dict[str, Any], reading: dict[str, Any], now: datetime) -> None:
    """The one thing that happens without the rep (spec 24.2). They can see it, and only an admin can undo it."""
    await _drop_earlier(session, contact.id, now)
    contact.do_not_contact, contact.do_not_contact_reason, contact.do_not_contact_at = True, f"Opted out by replying: {reading['summary'] or 'asked not to be contacted'}", now
    contact.sequence_status = "not_interested"
    for running in await _open(session, contact.id):
        running.replied_at = running.replied_at or now
        await engine.end(session, running, "do_not_contact", now=now)
    await session.execute(update(_d).where(_d.contact_id == contact.id, _d.status.in_(OPEN_DRAFT), _d.claimed_at.is_(None)).values(status="discarded", updated_at=now))
    await _task(session, contact, enrollment, request, action=OPTED_OUT_ACTION, title=f"{contact.name} opted out", description="They're marked do not contact and their campaign has stopped.", reading=reading, now=now)


async def _for_the_rep(session: AsyncSession, contact: ProspectRecord, enrollment: EnrollmentRecord | None, request: dict[str, Any], reading: dict[str, Any], answer: str | None, now: datetime, faq_notes: dict[str, Any] | None = None) -> None:
    await _drop_earlier(session, contact.id, now)
    await _task(session, contact, enrollment, request, action=reading["suggested_action"], title=f"{contact.name} replied: {REPLY_CATEGORIES[reading['category']]}", description=reading["reason"] or reading["summary"], reading=reading, now=now)
    if answer and enrollment is not None:
        on_linkedin = request.get("channel") == "linkedin"
        answers = {"rfc": request.get("rfc"), "thread_id": request.get("thread_id"), "subject": request.get("subject"), "inbox_id": request.get("inbox_id")}
        draft = _d(
            id=uuid.uuid4(), enrollment_id=enrollment.id, workspace=enrollment.workspace, contact_id=contact.id, account_company_id=contact.company_id, channel="reply_linkedin" if on_linkedin else REPLY_EMAIL, thread=None if on_linkedin else "reply", body=answer, generated_body=answer, generated_at=now, inputs={"answers": answers}, status="draft", created_at=now, updated_at=now,
        )  # fmt: skip
        checked = await draft_check.for_draft(session, draft, now, enrollment=enrollment, contact=contact)
        draft.body = draft.generated_body = checked.text if checked is not None else answer
        draft.inputs = {**(draft.inputs or {}), **(faq_notes or {})} or None
        session.add(draft)


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    run.status, run.ended_at, run.error = status, now, error
    request = run.request or {}
    contact = await session.get(ProspectRecord, uuid.UUID(request["contact_id"]))
    if contact is None:
        return
    enrollment = await session.get(_e, uuid.UUID(request["enrollment_id"]))
    reading = _reading(output, now.date())
    # A reply in a rep's own mailbox has ended the campaign and told them, so the only thing left is honouring an opt-out.
    from_mailbox = bool(request.get("from_mailbox"))
    if reading is None:
        if not from_mailbox:
            await _could_not_read(session, contact, enrollment, request, now)
    else:
        await _note_on_activity(session, request["activity_id"], {"reply_category": reading["category"], "reply_summary": reading["summary"], "reply_confidence": reading["confidence"], "reply_suggested_action": reading["suggested_action"], "touch_outcome": TOUCH_OUTCOMES.get(reading["category"]) or "none"})
        if reading["category"] == "opt_out":
            await _opted_out(session, contact, enrollment, request, reading, now)
        elif not from_mailbox:
            await _for_the_rep(session, contact, enrollment, request, reading, _words((output or {}).get("draft_reply")), now, await faq_service.notes_from(session, output))
    run.counts = {**(run.counts or {}), "category": reading["category"] if reading else None, "partial": partial}


async def note_failure(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """Nothing came back. What's held stays held, and the rep reads it themselves."""
    request = run.request or {}
    contact = await session.get(ProspectRecord, uuid.UUID(request["contact_id"]))
    if contact is not None and not request.get("from_mailbox"):
        await _could_not_read(session, contact, await session.get(_e, uuid.UUID(request["enrollment_id"])), request, now)


async def _carry_on(session: AsyncSession, contact: ProspectRecord, waiting: list[EnrollmentRecord], now: datetime) -> None:
    conf = await engine.settings(session)
    for enrollment in waiting:
        await engine.resume(session, enrollment, conf)
        # If something's come up meanwhile that stops them, the campaign's ended rather than resumed.
        if enrollment.status == "active":
            await pauses.write_again(session, enrollment.id, now, hold=REPLY_HOLD)
    for other in await _colleagues_waiting(session, contact):
        await engine.resume(session, other, conf)


async def _pause(session: AsyncSession, actor: Actor, waiting: list[EnrollmentRecord], payload: dict[str, Any], now: datetime) -> None:
    """A campaign paused by hand from here on: it shows under Paused, with a Resume that writes the held drafts again."""
    reason = _PAUSE_REASON.get(str(payload.get("category")), "replied_handling_personally")
    comment = f"They replied: {payload.get('summary') or 'see the reply on the timeline'}"[:2000]
    for enrollment in waiting:
        await session.execute(update(_d).where(_d.enrollment_id == enrollment.id, _d.status == "held", _d.hold_reason == REPLY_HOLD).values(hold_reason=pauses.HOLD, updated_at=now))
        await pauses.pause_enrollment(session, actor, enrollment, PauseBody(reason=reason, comment=comment), now)
        enrollment.pause_reason = f"{PAUSE_REASONS[reason]}: {comment}"[:500]


async def _wait_until(session: AsyncSession, contact: ProspectRecord, waiting: list[EnrollmentRecord], on: date | None, now: datetime) -> None:
    if on is None or on <= now.date():
        raise Unprocessable("Choose a date after today.")
    conf = await engine.settings(session)
    for enrollment in waiting:
        enrollment.paused_until, enrollment.pause_reason = timing.opening_on(on, enrollment.timezone, conf), f"They asked to wait until {on:%d %b}"
        await pauses.write_again(session, enrollment.id, now, hold=REPLY_HOLD)
    for other in await _colleagues_waiting(session, contact):
        other.paused_until = timing.opening_on(on, other.timezone, conf)


async def _end(session: AsyncSession, contact: ProspectRecord, reason: str, now: datetime) -> None:
    """The campaign's over, and the answer they're owed can still go if the rep wants it to."""
    for enrollment in await _open(session, contact.id):
        answers = (await session.execute(select(_d.id, _d.status).where(_d.enrollment_id == enrollment.id, _d.channel.in_(REPLY_CHANNELS), _d.status.in_(_NOT_SENT)))).all()
        enrollment.replied_at = enrollment.replied_at or now
        await engine.end(session, enrollment, reason, now=now)
        for draft_id, status in answers:
            await session.execute(update(_d).where(_d.id == draft_id).values(status=status, updated_at=now))


async def _add_referred(session: AsyncSession, actor: Actor, contact: ProspectRecord, referral: dict[str, Any] | None) -> uuid.UUID:
    name = ((referral or {}).get("name") or "").strip()
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    if not name or account is None:
        raise Unprocessable("They didn't say who to add. Add them yourself from the account.")
    first, _, last = name.partition(" ")
    created, _ = await create_prospects(session, actor, account, [PersonFacts(first_name=first, last_name=last, title=referral.get("title"), email=referral.get("email"), linkedin_url=referral.get("linkedin_url"))], source=REPLY_SLOT)
    if not created:
        raise Unprocessable("They're already on this account.")
    return created[0]


async def _prospect(session: AsyncSession, contact_id: uuid.UUID, company_id: uuid.UUID | None, mode: str, now: datetime) -> None:
    if company_id is None or not queueing.automatic_allowed():
        return
    slot = await queueing.usable_slot(session, mode)
    if slot is not None:
        section = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.company_id == company_id).limit(1))
        await queueing.queue_run(session, slot, company_id, mode, now, section=section, contact_id=contact_id)


async def decide(session: AsyncSession, actor: Actor, task_id: uuid.UUID, body: ReplyChoice, now: datetime) -> None:
    task = (await session.execute(select(tasks).where(tasks.c.id == task_id, tasks.c.source == TASK_SOURCE, tasks.c.status == "open", tasks.c.system_key.like(f"{REPLY_KEY}%")))).first()
    if task is None:
        raise NotFound("That's already been dealt with.")
    if not actor.is_admin and task.assigned_to_id != actor.user_id:
        raise Forbidden("This is someone else's to decide.")
    contact = await session.get(ProspectRecord, task.entity_id)
    if contact is None:
        raise NotFound("That contact isn't in the CRM any more.")
    payload = task.action_payload if isinstance(task.action_payload, dict) else {}
    waiting = await _waiting(session, contact.id)
    choice = body.choice
    if task.recommended_action == OPTED_OUT_ACTION and choice != "acknowledge":
        raise Unprocessable("They've opted out, and an admin is the only one who can undo that.")
    if choice == "acknowledge" and waiting and task.recommended_action != OPTED_OUT_ACTION:
        raise Unprocessable("Their campaign is waiting: choose what happens to it.")
    if choice in ("pause", "continue", "reschedule") and not waiting:
        raise Unprocessable("Their campaign isn't waiting for this any more.")
    if choice == "continue":
        await _carry_on(session, contact, waiting, now)
    elif choice == "pause":
        await _pause(session, actor, waiting, payload, now)
    elif choice == "reschedule":
        await _wait_until(session, contact, waiting, body.on, now)
    elif choice == "meeting_booked":
        contact.sequence_status = "meeting_booked"
        await _end(session, contact, "meeting_booked", now)
    elif choice in ("referral", "replace"):
        referral = payload.get("referral")
        # Prefilled from what they said. Someone wrong with nobody named means prospecting looks for the right person.
        if choice == "referral" or (referral or {}).get("name"):
            await _prospect(session, await _add_referred(session, actor, contact, referral), contact.company_id, "fix_contact", now)
        else:
            await _prospect(session, contact.id, contact.company_id, "replace", now)
        await _end(session, contact, "replied", now)
    if payload.get("activity_id"):
        await _note_on_activity(session, payload["activity_id"], {"reply_decision": choice, "reply_decided_by": str(actor.user_id), "reply_decided_at": now.isoformat()})
    await system_tasks.close(session, now=now, status="completed", task_id=task.id)
    await session.commit()


async def for_rep(session: AsyncSession, rep_id: uuid.UUID) -> list[ReplyDecision]:
    rows = (await session.execute(select(tasks).where(tasks.c.source == TASK_SOURCE, tasks.c.status == "open", tasks.c.assigned_to_id == rep_id, workspace.mine(tasks.c.workspace), tasks.c.system_key.like(f"{REPLY_KEY}%")).order_by(tasks.c.created_at.desc()))).all()
    found = []
    for task in rows:
        contact = await session.get(ProspectRecord, task.entity_id)
        if contact is None:
            continue
        payload = task.action_payload if isinstance(task.action_payload, dict) else {}
        company = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
        held = (await session.scalars(select(_d.id).where(_d.contact_id == contact.id, _d.status == "held", _d.hold_reason == REPLY_HOLD))).all()
        category = payload.get("category")
        found.append(ReplyDecision(
            task_id=task.id, contact_id=contact.id, contact_name=contact.name, company_name=company.name if company else None, category=category, category_label=REPLY_CATEGORIES.get(category), summary=payload.get("summary"), reason=payload.get("reason"), excerpt=payload.get("excerpt"),
            suggested_action=task.recommended_action, return_date=payload.get("return_date"), referral_name=(payload.get("referral") or {}).get("name"), opted_out=task.recommended_action == OPTED_OUT_ACTION, campaign_waiting=bool(await _waiting(session, contact.id)), held=len(held), received_at=payload.get("received_at"),
        ))  # fmt: skip
    return found
