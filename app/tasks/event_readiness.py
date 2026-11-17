"""Celery task: the daily event readiness check (an event's last three weeks). Makes one report per event per day; action items only while the Event tasks switch is ON."""

from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.event_readiness.check_event_readiness", bind=True, soft_time_limit=240, time_limit=300)
def check_event_readiness(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.events import readiness
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        out = await readiness.run_all(session, utc_now_naive())
        await session.commit()
        return out
