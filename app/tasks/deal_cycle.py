"""
Celery task: the deal cycle's tick (gtm.modules.dealcycle), every minute. The Google tokens live here in the classic app,
so this hands the module a way to get one. Outside production only the library runs, unless the schedule says otherwise.
"""
from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import select

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


class ConnectionTokens:
    """A person's Google access, refreshed and saved back as the mailbox sync does."""

    def __init__(self, session) -> None:
        self._session = session

    async def access_token(self, user_id: UUID) -> str:
        from app.clients.google_calendar import _refresh_token_if_needed
        from app.config import settings
        from app.models.user_email_connection import UserEmailConnection
        from gtm.integrations.google_workspace import GoogleError

        row = (await self._session.execute(select(UserEmailConnection).where(UserEmailConnection.user_id == user_id, UserEmailConnection.is_active.is_(True)).order_by(UserEmailConnection.connected_at.asc().nullslast(), UserEmailConnection.id.asc()).limit(1))).scalar_one_or_none()
        if row is None:
            raise GoogleError("No Google account is connected for the person this runs as. They can connect one in Settings.")
        try:
            updated = await _refresh_token_if_needed(dict(row.token_data or {}), settings.gmail_client_id, settings.gmail_client_secret)
        except Exception as error:
            raise GoogleError("Google needs their account connected again.") from error
        if updated != row.token_data:
            row.token_data = updated
        token = updated.get("token")
        if not token:
            raise GoogleError("Google needs their account connected again.")
        return token


@celery_app.task(name="app.tasks.deal_cycle.deal_cycle_tick", bind=True, soft_time_limit=280, time_limit=330)
def deal_cycle_tick(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.integrations.gmail import gmail_client
    from gtm.integrations.google_workspace import GoogleWorkspace
    from gtm.modules.dealcycle import notes, tick
    from gtm.modules.feedback import attachments as feedback_files
    from gtm.modules.feedback import service as feedback
    from gtm.modules.sourcing.runs import schedule_allowed

    async with task_session() as session:
        tokens = ConnectionTokens(session)
        result = await tick.run(session, GoogleWorkspace(tokens), gmail_client(), tokens, datetime.utcnow(), allowed=schedule_allowed())
        for audio_id in [*await notes.audio_waiting(session), *await feedback.audio_waiting(session, datetime.utcnow())]:
            _queue_transcript(audio_id)
        try:  # a screenshot or recording is kept 90 days after its task is live or closed; a failure here never stops the tick
            await feedback_files.purge(session, datetime.utcnow())
        except Exception:
            logger.exception("Couldn't remove old feedback attachments")
        return {key: value for key, value in result.items() if isinstance(value, (int, str, dict))}


_queued: set[UUID] = set()


def _queue_transcript(audio_id: UUID) -> None:
    """Once per worker. A lost one is caught by the stale-transcript sweep."""
    if audio_id in _queued:
        return
    _queued.add(audio_id)
    try:
        from app.tasks.sourcing import transcribe_sourcing_voice

        transcribe_sourcing_voice.delay(str(audio_id))
    except Exception:
        logger.exception("Couldn't queue a spoken account of a meeting for transcription")
