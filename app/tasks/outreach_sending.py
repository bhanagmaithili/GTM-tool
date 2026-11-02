"""
Celery tasks: campaign email through outreach inboxes (gtm.modules.outreach). Sends what's due each minute, and reads what came back
every 3 minutes. Staging runs on a copy of production's inboxes, so outside production both stay off unless the schedule flag is set.
"""
from __future__ import annotations

from datetime import datetime

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task


async def _with_sessions(work) -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from gtm.integrations.gmail import gmail_client
    from gtm.modules.prospect_runs.queueing import automatic_allowed

    if not automatic_allowed():
        return {"skipped": "outside production"}
    db = create_async_engine(settings.DATABASE_URL, echo=False)
    sessions = sessionmaker(db, class_=AsyncSession, expire_on_commit=False)
    try:
        return await work(sessions, gmail_client(), datetime.utcnow())
    finally:
        await db.dispose()


@celery_app.task(name="app.tasks.outreach_sending.send_outreach_email", bind=True, soft_time_limit=50, time_limit=58)
def send_outreach_email(self) -> dict:
    from app.tasks.deal_cycle import ConnectionTokens
    from gtm.modules.outreach.sender import run_sends

    async def work(sessions, gmail, now) -> dict:
        return await run_sends(sessions, gmail, now, tokens=ConnectionTokens)

    return _run_async_task(_with_sessions(work))


@celery_app.task(name="app.tasks.outreach_sending.sync_outreach_inboxes", bind=True, soft_time_limit=150, time_limit=170)
def sync_outreach_inboxes(self) -> dict:
    from gtm.modules.outreach.inbox_sync import run_sync

    return _run_async_task(_with_sessions(run_sync))
