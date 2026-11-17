"""Emails and Instantly hand-offs that are due: checked once more, then handed to the classic worker
(``app/tasks/sequence_runner.py``), which holds the Gmail and Instantly connections.

Before anything goes out: the stop rules, the person's sending window, the sender's daily cap and a gap since their
last send, a filled-in email (no blank merge field, Zippy's draft where the step needs one). A run is claimed with a
row lock and marked "sending", so a retry or a second worker never sends it twice.
"""
from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import fit_hold, message_check
from gtm.modules.sequences import engine, event_merge, rules, timing
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sequences.merge import label, pieces_in, render
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, SettingsRecord, StepRecord

SENT = ("sent", "bounced")
MAX_ATTEMPTS = 3


@dataclass
class SendJob:
    run_id: uuid.UUID
    kind: str
    contact_id: uuid.UUID
    sender_id: uuid.UUID | None
    to: str
    first_name: str = ""
    last_name: str = ""
    company: str = ""
    subject: str = ""
    body: str = ""
    in_reply_to: str | None = None
    gmail_thread_id: str | None = None
    campaign_id: str | None = None
    # Set by the worker once Gmail or Instantly has taken it (message_id, gmail_thread_id, sender_email): from then on a
    # failure never sends it again.
    delivered: dict[str, str | None] | None = None


async def needs_you(session: AsyncSession, run: RunRecord, enrollment: EnrollmentRecord, message: str) -> None:
    """A step can't go ahead without the sender: say why on the run, and give them a task to fix it."""
    now = engine.now_utc()
    run.status, run.attention, run.updated_at = "attention", message, now
    if run.task_id is None:
        step = await session.get(StepRecord, run.step_id) if run.step_id else None
        run.task_id = await engine.task_for(session, enrollment, step, run, now)


def _content(run: RunRecord, step: StepRecord | None) -> tuple[str, str]:
    if run.body:  # edited for this person, or drafted by Zippy
        return run.subject or "", run.body
    if step is None:
        return "", ""
    if run.variant == "B" and step.variant_b:
        return str(step.variant_b.get("subject") or step.subject or ""), str(step.variant_b.get("body") or step.body or "")
    return step.subject or "", step.body or ""


async def sent_since(session: AsyncSession, sender_id: uuid.UUID, since: datetime) -> tuple[int, datetime | None]:
    row = (await session.execute(
        select(func.count(), func.max(RunRecord.done_at)).join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
        .where(EnrollmentRecord.sender_id == sender_id, RunRecord.kind == "email", RunRecord.status.in_(SENT), RunRecord.done_at >= since, SequenceRecord.reviewed.is_(False))
    )).one()  # fmt: skip
    return int(row[0] or 0), row[1]


async def claim_due(session: AsyncSession, *, limit: int = 25) -> list[SendJob]:
    conf = await engine.settings(session)
    now = engine.now_utc()
    paused = {str(s) for s in conf.get("paused_senders") or []}
    cap = int(conf.get("daily_cap") or 40)
    workspace_tz = timing.zone(conf["workspace_timezone"])
    gap = (int(conf.get("min_gap_minutes") or 2), max(int(conf.get("min_gap_minutes") or 2), int(conf.get("max_gap_minutes") or 6)))
    rows = (await session.execute(
        select(RunRecord, EnrollmentRecord, SequenceRecord)
        .join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
        .where(RunRecord.status.in_(("scheduled", "queued")), RunRecord.due_at <= now, RunRecord.kind.in_(("email", "instantly")),
               EnrollmentRecord.status == "active", SequenceRecord.status == "active")
        .order_by(RunRecord.due_at).limit(200).with_for_update(of=RunRecord, skip_locked=True)
    )).all()  # fmt: skip
    jobs: list[SendJob] = []
    busy: set[uuid.UUID] = set()
    for run, enrollment, sequence in rows:
        if len(jobs) >= limit:
            break
        if (note := await fit_hold.note_of(session, enrollment.id)) is not None:
            await needs_you(session, run, enrollment, note)
            continue
        if (reason := await rules.stop_now(session, enrollment, conf)) is not None:
            await engine.end(session, enrollment, reason, now=now)
            continue
        tz = timing.zone(enrollment.timezone, conf["workspace_timezone"])
        window = timing.window_for(conf, sequence.settings, enrollment.timezone)
        step = await session.get(StepRecord, run.step_id) if run.step_id else None
        contact, account, sender = await engine.person(session, enrollment)
        if contact is None:
            continue
        if not (contact.email or "").strip():
            await needs_you(session, run, enrollment, "They have no email address. Add one, or skip this step.")
            continue
        if run.status == "scheduled" and not timing.in_window(now, tz, window):
            run.due_at = timing.next_open(now, tz, window, random.randint(0, 25))
            continue
        job = SendJob(run_id=run.id, kind=run.kind, contact_id=contact.id, sender_id=enrollment.sender_id, to=contact.email.strip(),
                      first_name=contact.first_name or "", last_name=contact.last_name or "", company=account.name if account else "")  # fmt: skip
        if run.kind == "instantly":
            if not (step and step.instantly_campaign_id):
                await needs_you(session, run, enrollment, "Pick the Instantly campaign for this step.")
                continue
            job.campaign_id = step.instantly_campaign_id
        else:
            sender_id = enrollment.sender_id
            if sender_id is None or str(sender_id) in paused or sender_id in busy:
                run.due_at = now + timedelta(minutes=30 if sender_id is not None and str(sender_id) in paused else 1)
                continue
            count, last = await sent_since(session, sender_id, timing.day_start(now, workspace_tz))
            if count >= cap:
                run.due_at = timing.next_open(timing.day_start(now, workspace_tz) + timedelta(days=1), tz, window, random.randint(0, 25))
                continue
            if last is not None and now - last < timedelta(minutes=random.randint(*gap)):
                run.due_at = last + timedelta(minutes=random.randint(*gap))
                continue
            if step is not None and step.ai_instructions and not run.body:
                await needs_you(session, run, enrollment, "Zippy writes this email for each person. Draft it, check it, then send.")
                continue
            subject, body = _content(run, step)
            if pieces_in(subject) or pieces_in(body):
                await needs_you(session, run, enrollment, "This email has an AI piece ({{ai: ...}}), which is only written in a campaign you review. Write the sentence yourself, or delete it.")
                continue
            values = await event_merge.fill(session, enrollment, engine.merge_values(contact, account, sender))
            subject, missing_subject = render(subject, values)
            body, missing_body = render(body, values)
            if missing := sorted(set(missing_subject + missing_body)):
                await needs_you(session, run, enrollment, f"Fill in {', '.join(label(f) for f in missing)}, or edit the email.")
                continue
            threaded = enrollment.gmail_thread_id and enrollment.last_message_id and (not subject.strip() or (step and step.thread_reply))
            if threaded:
                original = enrollment.thread_subject or subject
                subject = original if original.lower().startswith("re:") else f"Re: {original}"
                job.in_reply_to, job.gmail_thread_id = enrollment.last_message_id, enrollment.gmail_thread_id
            elif not subject.strip():
                await needs_you(session, run, enrollment, "The first email needs a subject.")
                continue
            if not body.strip():
                await needs_you(session, run, enrollment, "The email is empty.")
                continue
            # Words a rep wrote or checked for this person aren't changed for them. A step's own template takes the safe fixes.
            checked = message_check.check(body, first_name=contact.first_name, sender_name=sender.name if sender else None)
            if stops := (checked.stops if run.body else checked.stops_after_fix):
                await needs_you(session, run, enrollment, stops[0])
                continue
            body = body if run.body else checked.text
            job.subject, job.body = subject.strip(), body.strip()
            run.subject, run.body = job.subject, job.body
            busy.add(sender_id)
        run.status, run.claimed_at, run.attempts, run.updated_at = "sending", now, run.attempts + 1, now
        jobs.append(job)
    return jobs


async def record_sent(session: AsyncSession, run_id: uuid.UUID, *, message_id: str | None, gmail_thread_id: str | None,
                      sender_email: str | None, activity_id: uuid.UUID | None) -> None:  # fmt: skip
    run = await session.get(RunRecord, run_id)
    if run is None or run.status != "sending":
        return
    now = engine.now_utc()
    run.message_id, run.gmail_thread_id, run.sender_email, run.activity_id = message_id, gmail_thread_id, sender_email, activity_id
    enrollment = await session.get(EnrollmentRecord, run.enrollment_id)
    if enrollment is not None and run.kind == "email":
        enrollment.gmail_thread_id = enrollment.gmail_thread_id or gmail_thread_id
        enrollment.thread_subject = enrollment.thread_subject or run.subject
        enrollment.last_message_id = message_id or enrollment.last_message_id
    if run.task_id:
        await session.execute(update(engine.tasks).where(engine.tasks.c.id == run.task_id, engine.tasks.c.status == "open")
                              .values(status="completed", completed_at=now, updated_at=now))  # fmt: skip
    await engine.advance(session, run, status="sent", at=now)


async def record_delivered(session: AsyncSession, job: SendJob, *, error: str) -> None:
    """It went out, but recording it failed: record it as sent so no retry sends it again. If even that fails, the
    step is still marked sent (what follows waits until someone looks)."""
    sent = job.delivered or {}
    try:
        async with session.begin_nested():
            await record_sent(session, job.run_id, message_id=sent.get("message_id"), gmail_thread_id=sent.get("gmail_thread_id"),
                              sender_email=sent.get("sender_email"), activity_id=None)  # fmt: skip
    except Exception:
        now = engine.now_utc()
        await session.execute(update(RunRecord).where(RunRecord.id == job.run_id, RunRecord.status == "sending")
                              .values(status="sent", done_at=now, message_id=sent.get("message_id"), error=error[:2000], updated_at=now))  # fmt: skip


async def record_failed(session: AsyncSession, run_id: uuid.UUID, *, error: str, retry: bool, attention: str | None = None) -> None:
    run = await session.get(RunRecord, run_id)
    if run is None or run.status != "sending":
        return
    run.error = error[:2000]
    if retry and run.attempts < MAX_ATTEMPTS:
        run.status, run.due_at = "scheduled", engine.now_utc() + timedelta(minutes=10 * run.attempts)
        return
    enrollment = await session.get(EnrollmentRecord, run.enrollment_id)
    if enrollment is not None:
        await needs_you(session, run, enrollment, attention or f"Couldn't send it: {error[:200]}")


async def mailbox_health(session: AsyncSession, conf: dict) -> list[dict]:
    """Per sender, the last 7 days: sent, bounced, and whether automatic sending is paused for bounces."""
    since = engine.now_utc() - timedelta(days=7)
    rows = (await session.execute(
        select(EnrollmentRecord.sender_id, func.count(), func.count().filter(RunRecord.status == "bounced"))
        .join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id)
        .where(RunRecord.kind == "email", RunRecord.status.in_(SENT), RunRecord.done_at >= since, EnrollmentRecord.sender_id.is_not(None), SequenceRecord.reviewed.is_(False))
        .group_by(EnrollmentRecord.sender_id)
    )).all()  # fmt: skip
    paused = {str(s) for s in conf.get("paused_senders") or []}
    return [{"sender_id": sender, "sent": sent, "bounced": bounced, "rate": bounced / sent if sent else 0.0, "paused": str(sender) in paused}
            for sender, sent, bounced in rows]  # fmt: skip


async def pause_bouncing_mailboxes(session: AsyncSession) -> list[uuid.UUID]:
    """Stop automatic sends from a mailbox whose bounces pass the line, once it has sent enough in the week for a rate to mean something
    (Settings > Outreach, "Sends before an inbox can pause": the same number outreach inboxes use). Returns who was paused."""
    conf = await engine.settings(session)
    line = float(conf.get("bounce_pause_rate") or 0.03)
    enough = int(outreach_settings(conf)["bounce_min_sends"])
    paused = [h["sender_id"] for h in await mailbox_health(session, conf) if not h["paused"] and h["sent"] >= enough and h["rate"] > line]
    if paused:
        row = await session.get(SettingsRecord, 1)
        if row is None:
            row = SettingsRecord(id=1, settings={}, updated_at=engine.now_utc())
            session.add(row)
        row.settings = {**(row.settings or {}), "paused_senders": sorted({*(conf.get("paused_senders") or []), *(str(p) for p in paused)})}
    return paused
