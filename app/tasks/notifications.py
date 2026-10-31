"""
Celery task: the notifications tick. Every minute, run what's come due and deliver what's queued.

The rules and the queue live in the rebuilt app (gtm.modules.notifications). Gmail lives here, so the sending does too.
Each row is marked as sending and committed first, so overlapping ticks can't send one twice.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.notifications.notifications_tick", bind=True, soft_time_limit=240, time_limit=300)
def notifications_tick(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.notifications import schedule
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        due = await schedule.run_due(session, utc_now_naive())
        if due.demos:
            from app.tasks.ae_meeting_reminder import send_ae_meeting_reminder

            send_ae_meeting_reminder.delay()
        sent = await deliver_pending(session)
    return {"demos": due.demos, "backlog": due.backlog, "digests": due.digests, "rework": due.rework, "followups": due.followups, "sent": sent}


def email_allowed_here(address: str) -> bool:
    """Staging runs on a copy of production's data, so outside production only allowlisted addresses get mail."""
    from app.config import settings
    from app.services.weekly_digest import is_production_environment

    if is_production_environment():
        return True
    return address.lower() in {email.strip().lower() for email in settings.SALES_REPORT_NONPROD_RECIPIENTS.split(",") if email.strip()}


async def _send_from_mailbox(session, mailbox: str, to: str, subject: str, body: str, html: str | None) -> dict:
    """From a teammate's connected mailbox, when Settings names one rather than the Report Sender."""
    from sqlalchemy import select

    from app.clients.gmail_sender import send_gmail_email
    from app.models.user_email_connection import UserEmailConnection

    connection = await session.scalar(select(UserEmailConnection).where(UserEmailConnection.email_address == mailbox))
    if connection is None or not connection.token_data:
        return {"status": "failed", "error": f"{mailbox} isn't a connected mailbox any more."}
    result, token_data = await send_gmail_email(token_data=connection.token_data, from_email=connection.email_address, to=to, subject=subject, body=body, html_body=html, from_name="Beacon CRM")
    if token_data != connection.token_data:
        connection.token_data = token_data
    return result


async def _send_email(session, mailbox: str | None, row) -> None:
    from app.models.settings import WorkspaceSettings
    from app.services.report_delivery import deliver_report
    from gtm.modules.notifications import delivery
    from gtm.platform.types import utc_now_naive

    now = utc_now_naive()
    recipients = row.recipients or []
    to = recipients[0] if recipients else ""
    if not to:
        delivery.finished(row, "skipped", "Nobody to send to.", now)
        return
    if not email_allowed_here(to):
        delivery.finished(row, "skipped", "Not sent: outside production, only allowlisted addresses get mail.", now)
        return
    settings_row = await session.get(WorkspaceSettings, 1)
    report_sender = (settings_row.report_sender_connected_email or "").lower() if settings_row else ""
    if mailbox and mailbox != report_sender:
        result = await _send_from_mailbox(session, mailbox, to, row.subject or "", row.body, row.html)
    else:
        results = await deliver_report(session, recipients=[to], subject=row.subject or "", body=row.body, html_body=row.html, from_name="Beacon CRM")
        result = results[0] if results else {"status": "failed", "error": "Gmail gave no result."}
    if result.get("status") == "sent":
        delivery.finished(row, "sent", None, now)
    elif result.get("status") == "invalid_recipient" or result.get("permanent"):
        delivery.finished(row, "failed", str(result.get("error") or "That address can't receive mail."), now)
    else:
        delivery.try_again_or_fail(row, str(result.get("error") or "Gmail didn't send it."))


async def _send_chat(session, row) -> None:
    from gtm.integrations import google_chat
    from gtm.modules.notifications import delivery
    from gtm.platform.types import utc_now_naive

    url, problem = await delivery.chat_target(session, row)
    if url is None:
        delivery.finished(row, "skipped", problem, utc_now_naive())
        return
    try:
        await google_chat.post(url, row.body)
    except google_chat.ChatError as error:
        delivery.try_again_or_fail(row, str(error))
        return
    delivery.finished(row, "sent", None, utc_now_naive())


async def deliver_pending(session) -> int:
    """One row at a time, and one bad row never stops the rest."""
    from gtm.modules.notifications import delivery
    from gtm.modules.notifications import settings as notification_settings
    from gtm.platform.types import utc_now_naive

    await delivery.fail_lost(session, utc_now_naive())
    settings = await notification_settings.load(session)
    mailbox, paused = settings.sender_mailbox, settings.paused
    await session.commit()
    if paused:
        await delivery.skip_while_paused(session)
    sent = 0
    seen: set = set()
    for _ in range(delivery.batch_size()):
        row = await delivery.claim_next(session, seen)
        if row is None:
            break
        seen.add(row.id)
        try:
            if row.channel == "chat":
                await _send_chat(session, row)
            else:
                await _send_email(session, mailbox, row)
            sent += 1 if row.status == "sent" else 0
            await session.commit()
        except Exception:
            logger.exception("notifications: send %s failed", row.id)
            await session.rollback()
            row = await session.get(type(row), row.id, populate_existing=True)
            if row is not None:
                delivery.try_again_or_fail(row, "The send hit an error. The worker logs have it.")
                await session.commit()
    return sent
