"""
Celery task: mark meetings held from what happened after them.

Hourly. The evidence rules live in the rebuilt app (gtm.modules.meetings.autoheld): a tl;dv recording with a
transcript, the deal moving on within three days, or a follow-up email to their side within a day. Only meetings
with nothing logged are touched, and never one a rep has set, so a rep's outcome always wins.
"""
from __future__ import annotations

import logging
from datetime import datetime

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.meeting_outcomes.mark_meetings_held", bind=True, soft_time_limit=300, time_limit=600)
def mark_meetings_held(self) -> dict:
    return _run_async_task(_mark())


async def _mark() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from gtm.modules.advocacy.reference import mark_calls_given
    from gtm.modules.meetings.autoheld import mark_held

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with SessionLocal() as session:
            marked = await mark_held(session, datetime.utcnow())
            marked["reference_calls_given"] = await mark_calls_given(session, datetime.utcnow())  # D41-3: an approved reference request whose call shows in a synced meeting
            await session.commit()
        logger.info("meeting_outcomes: marked held %s", marked or "none")
        return marked
    finally:
        await engine.dispose()
