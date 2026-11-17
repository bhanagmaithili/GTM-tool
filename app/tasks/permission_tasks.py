"""Celery task: the daily permission tasks for Marketing (D37-3). OFF until an admin sets ``permission_tasks.on`` in the Marketing settings blob. It only reads Sales and writes Marketing tasks; nothing is sent."""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.permission_tasks.raise_permission_tasks", bind=True, soft_time_limit=100, time_limit=120)
def raise_permission_tasks(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.advocacy import permission_tasks

    async with task_session() as session:
        try:
            record, review = await permission_tasks.check(session)
            await session.commit()
        except Exception:  # a failed look must not reach anything else
            await session.rollback()
            logger.exception("permission tasks failed")
            return {"error": True}
        return {"slot": permission_tasks.SLOT, "record_tasks": record, "review_tasks": review}
