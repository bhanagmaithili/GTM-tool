"""
Celery task: the feedback board's tick (gtm.modules.feedback), every minute. It does nothing until an approver turns the AI read on.
"""
from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.feedback.feedback_tick", bind=True, soft_time_limit=120, time_limit=150)
def feedback_tick(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.feedback import read
    from gtm.platform.ai import claude_client
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        return {"read": await read.run(session, claude_client(), utc_now_naive())}
