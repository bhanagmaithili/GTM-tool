"""Celery task: the daily Marketing content-sequence runner (OFF until an admin turns the switch on in Sequences).

It makes, per approved sequence and period, one run, its step tasks and a draft content piece. It never posts, publishes or sends anything; with the switch off the first
query ends it.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.content_sequences.run_content_sequences", bind=True, soft_time_limit=100, time_limit=120)
def run_content_sequences(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.content_sequences import runner
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        return {"runs_made": await runner.sweep(session, utc_now_naive().date())}
