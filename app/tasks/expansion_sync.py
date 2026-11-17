"""Celery task: the daily look at Closed Won deals for the Marketing expansion records (OFF until an admin turns the switch on).

It only reads Sales and writes Marketing's own records and tasks; it never changes a deal and never sends anything. With the switch off the first query ends it.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.expansion_sync.sync_expansion", bind=True, soft_time_limit=100, time_limit=120)
def sync_expansion(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.expansion import service

    async with task_session() as session:
        if not (await service.settings(session)).auto_sync:
            return {"skipped": "switch off"}
        try:
            seen, added, plays = await service.sync(session, None)
            await session.commit()
        except Exception:  # never let a failed look at deals reach anything else
            await session.rollback()
            logger.exception("expansion sync failed")
            return {"error": True}
        return {"customers_seen": seen, "milestones_added": added, "plays_added": plays}
