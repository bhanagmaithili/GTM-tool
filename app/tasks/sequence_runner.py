"""
Celery task: send what sequences have due, every minute.

The rebuilt engine (gtm.modules.sequences) decides what's due and checks it once more (stop rules, sending hours,
daily caps, gaps, a filled-in email). This job holds the connections: it sends each email from the sender's own
connected Gmail, in the thread their earlier emails started, logs it, and hands Instantly steps to their campaign.
It also resumes people back from an out-of-office, takes stopped people out of Instantly, and pauses a mailbox
whose bounces pass the line.
"""
from __future__ import annotations

import logging
from datetime import datetime

from app.celery_app import celery_app
from app.config import settings
from app.tasks import push  # noqa: F401 - registers the phone-push task with the worker (app.tasks.push isn't in include)
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.sequence_runner.run_sequences", bind=True, soft_time_limit=240, time_limit=300)
def run_sequences(self) -> dict:
    return _run_async_task(_run())


async def _send_email(session, job) -> None:

    from app.clients.gmail_sender import send_gmail_email
    from app.models.activity import Activity
    from app.models.user import User
    from app.services.email_connections import primary_connection_stmt
    from gtm.integrations.gmail import with_signature
    from gtm.modules.sequences import sending
    from gtm.platform.outbound import BLOCKED_NOTE, may_reach

    if not may_reach(job.to):
        await sending.record_failed(session, job.run_id, error=BLOCKED_NOTE, retry=False, attention=BLOCKED_NOTE)
        return
    connection = (await session.execute(primary_connection_stmt(job.sender_id, active_only=True))).scalars().first() if job.sender_id else None
    if connection is None:
        await sending.record_failed(session, job.run_id, error="no mailbox", retry=False,
                                    attention="Connect your Gmail (Settings → Email & calendar), then try again.")  # fmt: skip
        return
    sender = await session.get(User, job.sender_id)
    result, token = await send_gmail_email(
        token_data=connection.token_data, from_email=connection.email_address, from_name=(sender.name if sender else None) or connection.email_address,
        to=job.to, subject=job.subject, body=with_signature(job.body, connection.signature), in_reply_to=job.in_reply_to, references=job.in_reply_to, thread_id=job.gmail_thread_id,
        include_footer=False, as_person=True, want_message_id=True,
    )  # fmt: skip
    if token != connection.token_data:
        connection.token_data, connection.updated_at = token, datetime.utcnow()
        session.add(connection)
    if result.get("status") != "sent":
        if result.get("reconnect_required") or "scope" in str(result.get("error") or ""):
            await sending.record_failed(session, job.run_id, error=str(result.get("error")), retry=False,
                                        attention="Your Gmail needs reconnecting (Settings → Email & calendar), then try again.")  # fmt: skip
        else:
            await sending.record_failed(session, job.run_id, error=str(result.get("error") or "Gmail send failed"), retry=True)
        return
    message_id = result.get("message_id") or result.get("id")
    # Gmail has it: from here on a failure must never send it again (see _deliver).
    job.delivered = {"message_id": message_id, "gmail_thread_id": result.get("thread_id"), "sender_email": connection.email_address}
    activity = Activity(
        contact_id=job.contact_id, type="email", source="sequence", medium="email", content=job.body, email_subject=job.subject,
        email_from=connection.email_address, email_to=job.to, email_message_id=message_id, external_source="gmail", created_by_id=job.sender_id,
    )  # fmt: skip
    session.add(activity)
    await session.flush()
    await sending.record_sent(session, job.run_id, message_id=message_id, gmail_thread_id=result.get("thread_id"),
                              sender_email=connection.email_address, activity_id=activity.id)  # fmt: skip


async def _hand_to_instantly(session, job) -> None:
    from app.clients.instantly import InstantlyClient, InstantlyError
    from gtm.modules.sequences import sending
    from gtm.platform.outbound import BLOCKED_NOTE, may_reach

    if not may_reach(job.to):
        await sending.record_failed(session, job.run_id, error=BLOCKED_NOTE, retry=False, attention=BLOCKED_NOTE)
        return
    try:
        await InstantlyClient().add_lead(campaign_id=job.campaign_id, email=job.to, first_name=job.first_name, last_name=job.last_name,
                                         company_name=job.company)  # fmt: skip
    except InstantlyError as error:
        await sending.record_failed(session, job.run_id, error=str(error), retry=True)
        return
    job.delivered = {"message_id": None, "gmail_thread_id": None, "sender_email": None}
    await sending.record_sent(session, job.run_id, message_id=None, gmail_thread_id=None, sender_email=None, activity_id=None)


async def _cleanup_instantly(session) -> int:
    """People who stopped after an Instantly hand-off come out of its campaigns too."""
    from sqlmodel import select

    from app.clients.instantly import InstantlyClient, InstantlyError
    from app.models.contact import Contact
    from gtm.modules.sequences.models import EnrollmentRecord

    pending = (await session.execute(select(EnrollmentRecord).where(EnrollmentRecord.instantly_cleanup.is_(True)).limit(25))).scalars().all()
    for enrollment in pending:
        contact = await session.get(Contact, enrollment.contact_id)
        try:
            if contact is not None and contact.email:
                await InstantlyClient().remove_lead_from_campaigns(contact.email)
            enrollment.instantly_cleanup = False
        except InstantlyError:
            logger.warning("Couldn't take %s out of Instantly yet; trying again next run", enrollment.contact_id)
    return len(pending)


async def _deliver(SessionLocal, job) -> bool:
    """Send one claimed step and record it, in its own session; False when something went wrong.

    A failure before Gmail or Instantly took it is retried. One after (logging it, moving the person on, the commit) is
    recorded as sent instead: retrying it would email them again.
    """
    from gtm.modules.sequences import sending

    async with SessionLocal() as session:
        try:
            if job.kind == "instantly":
                await _hand_to_instantly(session, job)
            else:
                await _send_email(session, job)
            await session.commit()
            return True
        except Exception:
            await session.rollback()
            logger.exception("Sequence step %s couldn't be sent", job.run_id)
    async with SessionLocal() as retry_session:
        if job.delivered is not None:
            await sending.record_delivered(retry_session, job, error="It went out, but recording it failed.")
        else:
            await sending.record_failed(retry_session, job.run_id, error="unexpected error", retry=True)
        await retry_session.commit()
    return False


async def _deal_stage_rule(session) -> dict | None:
    """R1.2: what a deal's stage does to the campaigns at its account (gtm/modules/outreach/deal_stage_rule.py). Does nothing while the setting is off.

    It shares this job's minute with the sending, so it must never be able to stop it: whatever it raises is logged, everything it had half done in this
    pass is undone (a savepoint), and the job carries on to claim and send as if the rule weren't there. It tries again next minute.
    """
    from gtm.modules.outreach import deal_stage_rule
    from gtm.platform.types import utc_now_naive

    try:
        async with session.begin_nested():
            return await deal_stage_rule.run(session, utc_now_naive())
    except Exception:
        logger.exception("The demo and Qualified lead rule failed this minute; nothing it started was kept, and sending carries on")
        return None


async def _run() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from gtm.modules.sequences import engine as sequences, sending

    db = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(db, class_=AsyncSession, expire_on_commit=False)
    sent = failed = 0
    try:
        async with SessionLocal() as session:
            resumed = await sequences.resume_due(session)
            paused = await sending.pause_bouncing_mailboxes(session)
            await session.commit()
            await _deal_stage_rule(session)
            await session.commit()
            jobs = await sending.claim_due(session)
            await session.commit()
        for job in jobs:
            if await _deliver(SessionLocal, job):
                sent += 1
            else:
                failed += 1
        async with SessionLocal() as session:
            cleaned = await _cleanup_instantly(session)
            await session.commit()
    finally:
        await db.dispose()
    return {"resumed": resumed, "paused_mailboxes": len(paused), "claimed": len(jobs), "sent": sent, "failed": failed, "instantly_cleanup": cleaned}
