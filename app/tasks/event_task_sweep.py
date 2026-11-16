"""Celery task: hourly sweep that keeps event tasks in line with owned, dated items (skipped while the Event tasks switch is OFF)."""
from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.event_task_sweep.sweep_event_tasks", bind=True, soft_time_limit=240, time_limit=300)
def sweep_event_tasks(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.events import task_sweep
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        out = await task_sweep.sweep(session, utc_now_naive())
        await session.commit()
        return out
