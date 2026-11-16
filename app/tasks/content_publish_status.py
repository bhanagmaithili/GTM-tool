"""Celery task: the hourly website status check for Marketing pages and articles that are on the website staging area.

It asks the Studio Publisher whether each staged (or edited) piece is live, edited or removed, and applies the answers; a live answer runs Mark as posted. It does NOTHING while the Studio slot
marketing.content_publish is OFF (the first query ends it). It never posts, publishes or sends anything, and never changes the website: it only reads.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.content_publish_status.check_content_publish_status", bind=True, soft_time_limit=100, time_limit=120)
def check_content_publish_status(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.content import publish_flow

    async with task_session() as session:
        counts = await publish_flow.check_all(session)
        await session.commit()
        return counts
