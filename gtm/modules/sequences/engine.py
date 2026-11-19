"""Moving people through a sequence: what comes next and when, tasks for steps a person does, and pausing,
resuming, skipping and stopping. Sending itself is ``sending``; replies, out-of-office and bounces are ``inbound``.

Every transition goes through here, whichever app triggers it (the classic call and task endpoints call in through
``app.services.sequences``), so a step is never done twice and nobody moves on after they should have stopped.
"""
from __future__ import annotations

import hashlib
import random
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text, column, func, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send.settings import sending_on
from gtm.modules.outreach import linkedin_rules
from gtm.modules.sequences import event_merge, phone_steps
from gtm.modules.sequences.conditions import condition_holds, own_condition_false  # noqa: F401  (condition_holds is read as engine.condition_holds elsewhere)
from gtm.modules.outreach import making as outreach_making
from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.models import ContactLinkedInLinkRecord as _link
from gtm.modules.outreach.vocabulary import FINISHED_ACTION
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import rules, stops, timing
from gtm.modules.sequences.merge import render, values_for
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, SettingsRecord, StepRecord
from gtm.modules.sequences.vocabulary import DEFAULT_SETTINGS, KINDS, MANUAL_KINDS, MANUAL_TASK, OPEN_ENROLLMENT, OPEN_RUN, outreach_settings
from gtm.platform.identity import UserRecord

tasks = table(
    "tasks", column("id", UUID), column("entity_type", String), column("entity_id", UUID), column("task_type", String),
    column("title", Text), column("description", Text), column("status", String), column("priority", String), column("source", String),
    column("due_at"), column("enrollment_id", UUID), column("step_id", UUID), column("created_by_id", UUID),
    column("assigned_to_id", UUID), column("completed_at"), column("created_at"), column("updated_at"), column("workspace", String),
)  # fmt: skip
_workspace = table("workspace_settings", column("id"), column("analytics_settings"))


def now_utc() -> datetime:
    return datetime.utcnow()


async def settings(session: AsyncSession) -> dict[str, Any]:
    """The workspace's sending rules (Settings → Sequences), with the workspace time zone for cap counting."""
    row = await session.get(SettingsRecord, 1)
    stored = row.settings if row and isinstance(row.settings, dict) else {}
    analytics = await session.scalar(select(_workspace.c.analytics_settings).where(_workspace.c.id == 1))
    tz = analytics.get("workspace_timezone") if isinstance(analytics, dict) else None
    return {**DEFAULT_SETTINGS, **stored, "workspace_timezone": tz or "UTC"}


def window_of(conf: dict, sequence: SequenceRecord | None, tz_name: str | None) -> timing.Window:
    """When this sequence works for someone: its own hours, else for a reviewed campaign the Outreach settings', else the workspace's."""
    overrides = dict(sequence.settings or {}) if sequence else {}
    if sequence is not None and sequence.reviewed:
        outreach = outreach_settings(conf)
        overrides = {"window_start": outreach["window_start"], "window_end": outreach["window_end"], "days": outreach["days"], **{k: v for k, v in overrides.items() if v not in (None, "", [])}}
    return timing.window_for(conf, overrides, tz_name)


async def steps_of(session: AsyncSession, version_id: uuid.UUID | None) -> list[StepRecord]:
    if version_id is None:
        return []
    return list((await session.scalars(select(StepRecord).where(StepRecord.version_id == version_id).order_by(StepRecord.order))).all())


def variant_for(enrollment_id: uuid.UUID, step: StepRecord) -> str | None:
    """Half the people get the step's B version, chosen once and kept."""
    if not step.variant_b:
        return None
    return "B" if int(hashlib.sha1(f"{enrollment_id}{step.id}".encode()).hexdigest(), 16) % 2 else "A"


async def person(session: AsyncSession, enrollment: EnrollmentRecord) -> tuple[ProspectRecord | None, AccountRecord | None, UserRecord | None]:
    contact = await session.get(ProspectRecord, enrollment.contact_id)
    account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
    sender = await session.get(UserRecord, enrollment.sender_id) if enrollment.sender_id else None
    return contact, account, sender


async def assigned_sender(session: AsyncSession, contact: ProspectRecord | None) -> str | None:
    """Who a prospect would hear from: their SDR, else their rep (AE), else nobody (the sign-off is then "The Beacon team"). Never whoever is looking at a preview."""
    if contact is None:
        return None
    for user_id in (contact.sdr_id, contact.assigned_to_id):
        user = await session.get(UserRecord, user_id) if user_id else None
        if user is not None and user.name and user.role != "ceo":  # the CEO is never the named sender of anything a prospect sees
            return user.name
    return None


def merge_values(contact: ProspectRecord, account: AccountRecord | None, sender: UserRecord | None) -> dict[str, str]:
    return values_for(first_name=contact.first_name, last_name=contact.last_name, title=contact.title,
                      company=account.name if account else None, sender_name=sender.name if sender and sender.role != "ceo" else None)  # fmt: skip  # never the CEO's name: "The Beacon team"


async def _task(session: AsyncSession, enrollment: EnrollmentRecord, step: StepRecord | None, run: RunRecord, title: str,
                description: str | None, now: datetime) -> uuid.UUID:  # fmt: skip
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="contact", entity_id=enrollment.contact_id, task_type="manual", title=title[:500], description=description,
        status="open", priority="medium", source="cadence", due_at=run.due_at, enrollment_id=enrollment.id, step_id=step.id if step else None,
        created_by_id=enrollment.enrolled_by, assigned_to_id=enrollment.sender_id or enrollment.enrolled_by, created_at=now, updated_at=now, workspace=enrollment.workspace,
    ))  # fmt: skip
    return task_id


async def task_for(session: AsyncSession, enrollment: EnrollmentRecord, step: StepRecord | None, run: RunRecord, now: datetime, *, manual_linkedin: bool = False) -> uuid.UUID:
    """The task a person does for this step: the step's own title (merged), or a plain one."""
    contact, account, sender = await person(session, enrollment)
    name = " ".join(p for p in (contact.first_name, contact.last_name) if p) if contact else "them"
    values = await event_merge.fill(session, enrollment, merge_values(contact, account, sender)) if contact else {}
    if run.kind == "email":
        title = f"Review and send the email to {name}" if not run.attention else f"Fix the email to {name}"
        description = run.attention
    else:
        title = f"LinkedIn (manual): {name}" if manual_linkedin else render(step.title, values)[0] if step and step.title else f"{KINDS.get(run.kind, 'Task')}: {name}"
        description = render(step.notes, values)[0] if step and step.notes else None
    return await _task(session, enrollment, step, run, title, description, now)


async def schedule_next(session: AsyncSession, enrollment: EnrollmentRecord, *, after: int, base: datetime, conf: dict) -> RunRecord | None:
    """Create the run for the first step after step ``after`` whose "only if" holds; finish the enrollment if none is left."""
    steps = await steps_of(session, enrollment.version_id)
    contact, _account, _sender = await person(session, enrollment)
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
    window = window_of(conf, sequence, enrollment.timezone)
    reviewed = bool(sequence and sequence.reviewed)
    now = now_utc()
    past = enrollment.id in await stops.past_optout(session, [enrollment.id])
    for index in range(after, len(steps)):
        step, number = steps[index], index + 1
        no_email = reviewed and contact is not None and step.kind == "email" and not rules.can_be_emailed(contact, past)
        linkedin = await linkedin_rules.decide(session, step, contact.id, enrollment.sender_id, logged_status=contact.linkedin_status, enrollment_id=enrollment.id) if reviewed and contact is not None and step.kind == "linkedin" else None
        by_hand = linkedin == linkedin_rules.MANUAL
        # What's known about the connection decides a campaign's LinkedIn steps, rather than the step's own condition.
        settled = linkedin in (linkedin_rules.DRAFT, linkedin_rules.MANUAL)
        skip_linkedin = linkedin is not None and not settled
        # A WhatsApp or iMessage has nowhere to go without a number, so in a campaign it's skipped for them, whatever the step's own condition says.
        # A call too (R3.3, 20 Nov 2026): with no number, or one a rep marked wrong, there is nothing to dial, so the rep isn't asked again. It comes back when a number does (phone_steps).
        no_phone = reviewed and contact is not None and step.kind in phone_steps.NEEDS_NUMBER and not phone_steps.dialable(contact)
        # A reviewed Marketing sequence honours a step's own "only if" on its LinkedIn steps too (E47-4): a false one skips the step and the sequence goes on.
        own_false = own_condition_false(step, sequence, contact)
        if contact is None or not (settled or condition_holds(step, contact)) or own_false or no_email or skip_linkedin or no_phone:
            session.add(RunRecord(id=uuid.uuid4(), enrollment_id=enrollment.id, step_id=step.id, step_number=number, kind=step.kind,
                                  status="skipped", outcome=linkedin if skip_linkedin else "no_usable_email" if no_email else "no_phone" if no_phone else "condition", due_at=base, done_at=base, created_at=now, updated_at=now))  # fmt: skip
            continue
        if by_hand:
            # A task on the side, so it doesn't hold up the emails after it: a rep Watchtower doesn't send for would otherwise have no drafts at all (spec 31.13).
            # It comes due in working hours like any step, so nobody starts the week overdue.
            side = RunRecord(id=uuid.uuid4(), enrollment_id=enrollment.id, step_id=step.id, step_number=number, kind=step.kind, status="skipped", outcome=MANUAL_TASK, due_at=timing.due_after(base, step.wait_amount, step.wait_unit, tz, window), done_at=base, created_at=now, updated_at=now)
            session.add(side)
            await session.flush()
            side.task_id = await task_for(session, enrollment, step, side, now, manual_linkedin=True)
            # The note is still written for them, to copy across or approve on Review & send.
            _, account, sender = await person(session, enrollment)
            session.add(outreach_making.blank_draft(enrollment, side, step, contact.id, contact.company_id, thread=None, values=await event_merge.fill(session, enrollment, merge_values(contact, account, sender)), conf=conf, now=now))
            continue
        jitter = random.randint(0, 25) if step.kind in ("email", "instantly") and not reviewed else 0
        due = timing.due_after(base, step.wait_amount, step.wait_unit, tz, window, jitter)
        review = step.kind == "email" and (reviewed or step.email_mode == "review")
        run = RunRecord(id=uuid.uuid4(), enrollment_id=enrollment.id, step_id=step.id, step_number=number, kind=step.kind,
                        status="waiting" if step.kind in MANUAL_KINDS or review else "scheduled", due_at=due,
                        variant=None if reviewed else variant_for(enrollment.id, step), created_at=now, updated_at=now)  # fmt: skip
        session.add(run)
        await session.flush()
        if run.status == "waiting" and not (reviewed and step.kind in outreach_making.NO_TASK_KINDS):
            run.task_id = await task_for(session, enrollment, step, run, now)
        if reviewed and step.kind in outreach_making.DRAFT_KINDS:
            account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
            sender = await session.get(UserRecord, enrollment.sender_id) if enrollment.sender_id else None
            thread = "reply" if step.thread_reply and any(earlier.kind == "email" for earlier in steps[:index]) else "new"
            session.add(outreach_making.blank_draft(enrollment, run, step, contact.id, contact.company_id, thread=thread, values=await event_merge.fill(session, enrollment, merge_values(contact, account, sender)), conf=conf, now=now))
        enrollment.current_step = number
        return run
    enrollment.status, enrollment.completed_at, enrollment.stop_reason = "completed", base, "out_of_steps"
    if reviewed and contact is not None:
        contact.sequence_status = "no_response"
        await system_tasks.add(
            session, action=FINISHED_ACTION, title=f"Campaign finished: {contact.name}", description="No reply after the last step. Nurture them and try again in 90 days, or close.", entity_type="contact", entity_id=contact.id,
            assigned_to=enrollment.sender_id or enrollment.enrolled_by, payload={"sequence_id": str(enrollment.sequence_id)}, system_key=f"campaign_finished:{enrollment.id}", now=now, enrollment_id=enrollment.id,
        )  # fmt: skip
    return None


async def _dismiss_tasks(session: AsyncSession, enrollment_id: uuid.UUID, now: datetime) -> None:
    await session.execute(update(tasks).where(tasks.c.enrollment_id == enrollment_id, tasks.c.status == "open")
                          .values(status="dismissed", completed_at=now, updated_at=now))  # fmt: skip


async def end(session: AsyncSession, enrollment: EnrollmentRecord, reason: str, *, now: datetime | None = None) -> None:
    """Stop (or take out, for reason "removed") an enrollment: nothing more is sent, its open tasks go."""
    now = now or now_utc()
    if enrollment.status not in OPEN_ENROLLMENT:
        return
    enrollment.status = "removed" if reason == "removed" else "stopped"
    enrollment.stop_reason, enrollment.stopped_at, enrollment.paused_until = reason, now, None
    await session.execute(update(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status.in_(OPEN_RUN))
                          .values(status="cancelled", updated_at=now))  # fmt: skip
    await _dismiss_tasks(session, enrollment.id, now)
    await outreach_making.close_for_enrollment(session, enrollment.id, now)
    handed = await session.scalar(select(RunRecord.id).where(RunRecord.enrollment_id == enrollment.id, RunRecord.kind == "instantly",
                                                             RunRecord.status == "sent").limit(1))  # fmt: skip
    enrollment.instantly_cleanup = handed is not None


async def pause(session: AsyncSession, enrollment: EnrollmentRecord, *, until: datetime | None, reason: str) -> None:
    """Hold someone where they are; their open task leaves My day until they resume."""
    if enrollment.status != "active":
        return
    now = now_utc()
    enrollment.status, enrollment.paused_until, enrollment.pause_reason = "paused", until, reason
    await _dismiss_tasks(session, enrollment.id, now)
    await session.execute(update(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status == "waiting")
                          .values(task_id=None, updated_at=now))  # fmt: skip


async def resume(session: AsyncSession, enrollment: EnrollmentRecord, conf: dict) -> None:
    """Carry on from where they paused: anything already due happens at the next sending window."""
    if enrollment.status != "paused":
        return
    now = now_utc()
    enrollment.status, enrollment.paused_until, enrollment.pause_reason = "active", None, None
    if (reason := await rules.stop_now(session, enrollment, conf)) is not None:
        await end(session, enrollment, reason, now=now)
        return
    tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    window = window_of(conf, sequence, enrollment.timezone)
    runs = (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status.in_(OPEN_RUN)))).all()
    for run in runs:
        if run.due_at is None or run.due_at < now:
            run.due_at = timing.next_open(now, tz, window, random.randint(0, 25))
        if run.status == "waiting" and run.task_id is None and not (sequence is not None and sequence.reviewed and run.kind in outreach_making.NO_TASK_KINDS):
            step = await session.get(StepRecord, run.step_id) if run.step_id else None
            run.task_id = await task_for(session, enrollment, step, run, now)
    if not runs:
        # Their step ended while they were paused (skipped, or sent just as they paused), so nothing came next yet.
        ended = await session.scalar(select(func.max(RunRecord.done_at)).where(RunRecord.enrollment_id == enrollment.id))
        run = await schedule_next(session, enrollment, after=enrollment.current_step, base=ended or now, conf=conf)
        if run is not None and run.due_at is not None and run.due_at < now:
            run.due_at = timing.next_open(now, tz, window, random.randint(0, 25))
            if run.task_id:
                await session.execute(update(tasks).where(tasks.c.id == run.task_id).values(due_at=run.due_at))
    # They accepted while paused: the acceptance only reached campaigns in progress, so the messages that waited on it come back now.
    if await _accepted(session, enrollment) and not await _message_out(session, enrollment):
        await bring_back_waiting(session, enrollment, now=now)


async def resume_due(session: AsyncSession) -> int:
    """People whose pause had an end date (an out-of-office return) carry on."""
    conf = await settings(session)
    due = (await session.scalars(select(EnrollmentRecord).where(
        EnrollmentRecord.status == "paused", EnrollmentRecord.paused_until.is_not(None), EnrollmentRecord.paused_until <= now_utc()))).all()  # fmt: skip
    for enrollment in due:
        await resume(session, enrollment, conf)
    return len(due)


async def advance(session: AsyncSession, run: RunRecord, *, status: str, outcome: str | None = None, at: datetime | None = None) -> None:
    """A step is over (done, sent or skipped): unless the person must stop now, schedule what comes next."""
    at = at or now_utc()
    run.status, run.done_at, run.outcome, run.updated_at = status, at, outcome or run.outcome, at
    await outreach_making.close_for_run(session, run.id, status, at)
    enrollment = (await session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.id == run.enrollment_id).with_for_update())).first()
    if enrollment is None or enrollment.status != "active":
        return
    # A step brought back on the side, like a LinkedIn message after an acceptance, ends by itself: the campaign has already moved past it.
    if run.step_number < (enrollment.current_step or 0):
        # The next message that waited on the same acceptance comes back, one at a time as each earlier one ends.
        await bring_back_waiting(session, enrollment, after=run, now=at)
        return
    conf = await settings(session)
    if (reason := await rules.stop_now(session, enrollment, conf)) is not None:
        await end(session, enrollment, reason, now=at)
        return
    await schedule_next(session, enrollment, after=run.step_number, base=at, conf=conf)


async def _accepted(session: AsyncSession, enrollment: EnrollmentRecord) -> bool:
    return await session.scalar(select(_link.id).where(_link.contact_id == enrollment.contact_id, _link.user_id == enrollment.sender_id, _link.status.in_(linkedin_rules.CONNECTED_OR_LATER)).limit(1)) is not None


async def _message_out(session: AsyncSession, enrollment: EnrollmentRecord, but: RunRecord | None = None) -> bool:
    """A LinkedIn message of this campaign is already back with the rep and not sent yet: on Review & send, or as a by-hand task. The next one waits behind it."""
    r = RunRecord
    _not = (r.id != but.id,) if but is not None else ()
    back = select(r.id).where(r.enrollment_id == enrollment.id, r.kind == "linkedin", r.status.in_(OPEN_RUN), r.step_number < (enrollment.current_step or 0), *_not)
    by_hand = (select(r.id).join(StepRecord, StepRecord.id == r.step_id).join(tasks, tasks.c.id == r.task_id)
               .where(r.enrollment_id == enrollment.id, r.outcome == MANUAL_TASK, StepRecord.linkedin_category != "connection", tasks.c.status == "open", *_not))  # fmt: skip
    return await session.scalar(back.limit(1)) is not None or await session.scalar(by_hand.limit(1)) is not None


async def bring_back_waiting(session: AsyncSession, enrollment: EnrollmentRecord, *, now: datetime, after: RunRecord | None = None) -> bool:
    """The earliest LinkedIn message of this campaign still waiting on an acceptance comes back as a waiting step with a draft on Review & send.

    ``after`` is None when they have just accepted: it is due now. Otherwise it's the message that has just ended, and the next one falls due its own wait after that, as any follow-up does.
    Only for someone who has accepted. The rep still approves it."""
    query = select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status == "skipped", RunRecord.outcome == linkedin_rules.WAITING_ACCEPT)
    run = await session.scalar(query.order_by(RunRecord.step_number).limit(1))
    step = await session.get(StepRecord, run.step_id) if run is not None and run.step_id else None
    contact, account, sender = await person(session, enrollment)
    if run is None or step is None or contact is None:
        return False
    if after is not None:
        accepted = await session.scalar(select(_link.id).where(
            _link.contact_id == contact.id, _link.user_id == enrollment.sender_id,
            _link.status.in_(linkedin_rules.CONNECTED_OR_LATER)).limit(1))  # fmt: skip
        if accepted is None or await _message_out(session, enrollment, after):
            return False
    conf = await settings(session)
    due = now
    if after is not None:
        sequence = await session.get(SequenceRecord, enrollment.sequence_id)
        due = timing.due_after(now, step.wait_amount, step.wait_unit, timing.zone(enrollment.timezone, conf["workspace_timezone"]), window_of(conf, sequence, enrollment.timezone))
    if not await sending_on(session, enrollment.sender_id):
        # For a rep Watchtower doesn't send for it comes back as their LinkedIn steps are: a task beside the campaign, with its note written.
        run.outcome, run.due_at, run.updated_at = MANUAL_TASK, due, now
        run.task_id = await task_for(session, enrollment, step, run, now, manual_linkedin=True)
    else:
        run.status, run.outcome, run.done_at, run.due_at, run.updated_at = "waiting", None, None, due, now
    session.add(outreach_making.blank_draft(enrollment, run, step, contact.id, contact.company_id, thread=None, values=await event_merge.fill(session, enrollment, merge_values(contact, account, sender)), conf=conf, now=now))
    return True


async def complete_task(session: AsyncSession, task_id: uuid.UUID, *, contact_id: uuid.UUID | None = None, outcome: str | None = None) -> bool:
    """A step's task was done (a call logged, a LinkedIn touch, marked done). Claimed once, so a double save advances once."""
    now = now_utc()
    claim = (update(tasks).where(tasks.c.id == task_id, tasks.c.status == "open", tasks.c.source == "cadence", tasks.c.enrollment_id.is_not(None))
             .values(status="completed", completed_at=now, updated_at=now).returning(tasks.c.id))  # fmt: skip
    if contact_id is not None:
        claim = claim.where(tasks.c.entity_type == "contact", tasks.c.entity_id == contact_id)
    if (await session.execute(claim)).first() is None:
        return False
    run = (await session.scalars(select(RunRecord).where(RunRecord.task_id == task_id, RunRecord.status.in_(OPEN_RUN)))).first()
    if run is not None:
        await advance(session, run, status="done", outcome=outcome, at=now)
        return True
    # A manual LinkedIn step beside the campaign: it's been sent by hand, so its note can't be approved and sent again.
    beside = (await session.scalars(select(RunRecord).where(RunRecord.task_id == task_id, RunRecord.outcome == MANUAL_TASK))).first()
    if beside is not None:
        await outreach_making.close_for_run(session, beside.id, "done", now)
        await _by_hand_done(session, beside, now)
    return True


async def _by_hand_done(session: AsyncSession, run: RunRecord, now: datetime) -> None:
    """A by-hand LinkedIn task was ticked done. A connection request is now pending for that rep, so a message waiting on it knows; a message makes the next waiting one due."""
    from gtm.modules.outreach import linkedin_touch

    step = await session.get(StepRecord, run.step_id) if run.step_id else None
    enrollment = await session.get(EnrollmentRecord, run.enrollment_id)
    if step is None or enrollment is None or run.kind != "linkedin":
        return
    if step.linkedin_category == "connection":
        if enrollment.sender_id is not None:
            await linkedin_touch.set_link(session, enrollment.contact_id, enrollment.sender_id, "pending", now, source="manual_log")
    elif enrollment.status == "active":
        await bring_back_waiting(session, enrollment, after=run, now=now)


async def skip(session: AsyncSession, run: RunRecord) -> None:
    now = now_utc()
    if run.task_id:
        await session.execute(update(tasks).where(tasks.c.id == run.task_id, tasks.c.status == "open")
                              .values(status="dismissed", completed_at=now, updated_at=now))  # fmt: skip
    await advance(session, run, status="skipped", outcome="skipped", at=now)


async def follow_owner_change(session: AsyncSession, contact_id: uuid.UUID, new_owner: uuid.UUID, old_owner: uuid.UUID | None) -> int:
    """A prospect changed hands: their sequence now sends as, and gives tasks to, the new owner."""
    query = select(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact_id, EnrollmentRecord.status.in_(OPEN_ENROLLMENT))
    if old_owner is not None:
        query = query.where(EnrollmentRecord.sender_id == old_owner)
    moved = (await session.scalars(query)).all()
    for enrollment in moved:
        enrollment.sender_id = new_owner
        await session.execute(update(tasks).where(tasks.c.enrollment_id == enrollment.id, tasks.c.status == "open")
                              .values(assigned_to_id=new_owner, updated_at=now_utc()))  # fmt: skip
    return len(moved)
