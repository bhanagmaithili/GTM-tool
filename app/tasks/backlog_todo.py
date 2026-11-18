"""Celery task: the daily My day to-do sweep for the Marketing backlog. Does nothing while ``backlog_todo.on`` is OFF (its default), and the guarded auto-ask does nothing while ``backlog_auto_suggest.on`` is OFF (also its default: it spends a Studio run per channel). Nothing is sent or posted."""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.backlog_todo.sweep_backlog_todo", bind=True, soft_time_limit=100, time_limit=120)
def sweep_backlog_todo(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.marketing_backlog import todo, todo_suggest
    from gtm.platform.types import utc_now_naive

    out: dict = {}
    async with task_session() as session:
        now = utc_now_naive()
        try:
            out["todo"] = await todo.sweep(session, now)
            await session.commit()
        except Exception:  # a failed pass must not stop the next one
            await session.rollback()
            logger.exception("backlog todo sweep failed")
            out["todo_error"] = True
        try:
            out["auto_ask"] = await todo_suggest.run(session, now)
            await session.commit()
        except Exception:
            await session.rollback()
            logger.exception("backlog auto-ask failed")
            out["auto_ask_error"] = True
    return out
