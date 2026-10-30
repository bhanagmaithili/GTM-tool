"""
Celery task: the sourcing tick. Every minute, fire scheduled research runs, start queued ones and poll running ones.

The work lives in the rebuilt app (gtm.modules.sourcing.runs). Each run is claimed with SKIP LOCKED, so a tick that
overlaps the last one just skips what's taken, and a run's progress is in the database, not in this process.
"""
from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.sourcing.sourcing_tick", bind=True, soft_time_limit=300, time_limit=360)
def sourcing_tick(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.sourcing.runs import tick

    async with task_session() as session:
        return await tick(session)
