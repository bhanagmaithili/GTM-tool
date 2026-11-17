"""Celery task: the monthly Marketing review-ask check (OFF until an admin turns the monthly check on in Review asks settings).

It drafts one Review ask per eligible customer for its account owner, in Review and send. It never sends anything: the owner approves, and sending has its own switch (OFF).
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.review_asks.draft_review_asks", bind=True, soft_time_limit=100, time_limit=120)
def draft_review_asks(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.advocacy import review_ask
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        return {"drafted": await review_ask.monthly(session, utc_now_naive())}
