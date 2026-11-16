"""Celery task: capture emailed replies to event approval requests as notes (OFF).

Every 5 minutes. With the event settings ``approval_email_enabled`` and ``approval_email_reply_capture_enabled`` not both on, the first query ends it:
no mailbox is opened, nothing is written. It reads the mailbox approval emails are sent from (the Notifications sender mailbox, else the Report Sender),
read only, through gtm.modules.events.approval_reply_reader. A reply is only ever a note; it never approves or rejects anything.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.event_approval_replies.capture_approval_replies", bind=True, soft_time_limit=100, time_limit=120)
def capture_approval_replies(self) -> dict:
    return _run_async_task(_tick())


async def _token_for_sender(session) -> str:
    """A working access token for the mailbox approval emails are sent from. NeedsReadAccess when it was connected for sending only."""
    from sqlalchemy import select

    from app.clients.gmail_sender import _refresh_token_if_needed
    from app.models.settings import WorkspaceSettings
    from app.models.user_email_connection import UserEmailConnection
    from gtm.modules.events.approval_reply_reader import NEEDS_READ_ACCESS, READ_SCOPE, NeedsReadAccess
    from gtm.modules.notifications import settings as notification_settings

    named = (await notification_settings.load(session)).sender_mailbox
    workspace = await session.get(WorkspaceSettings, 1)
    report_sender = (workspace.report_sender_connected_email or "").lower() if workspace else ""
    if named and named != report_sender:
        row = await session.scalar(select(UserEmailConnection).where(UserEmailConnection.email_address == named))
        holder, token_data = row, dict(row.token_data or {}) if row else {}
    else:
        holder, token_data = workspace, dict(workspace.report_sender_token_data or {}) if workspace else {}
    if holder is None or not token_data or READ_SCOPE not in set(token_data.get("scopes") or []):
        raise NeedsReadAccess(NEEDS_READ_ACCESS)
    updated = await _refresh_token_if_needed(token_data)
    if updated != token_data:
        if holder is workspace:
            holder.report_sender_token_data = updated
        else:
            holder.token_data = updated
        await session.commit()
    return str(updated["token"])


async def _tick() -> dict:
    from app.database import task_session
    from gtm.integrations.gmail import GmailError, gmail_client
    from gtm.modules.events import approval_reply, config
    from gtm.modules.events.approval_reply_reader import GmailReplyReader, NeedsReadAccess
    from gtm.modules.prospect_runs.queueing import automatic_allowed
    from gtm.platform.types import utc_now_naive

    if not automatic_allowed():
        return {"skipped": "outside production"}
    async with task_session() as session:
        if not approval_reply.switch_on(await config.get(session)):
            return {"switch_on": False}

        async def token() -> str:
            return await _token_for_sender(session)

        try:
            return (await approval_reply.capture_replies(session, GmailReplyReader(gmail_client(), token), utc_now_naive())).as_dict()
        except NeedsReadAccess as problem:
            logger.warning("event approval replies: %s", problem)
            return {"switch_on": True, "error": str(problem)}
        except GmailError as problem:
            await session.rollback()
            logger.warning("event approval replies: Gmail said %s", problem)
            return {"switch_on": True, "error": "Gmail could not be read."}
