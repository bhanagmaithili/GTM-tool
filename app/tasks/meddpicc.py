"""
Celery task: the morning's MEDDPICC reminder (gtm.modules.meddpicc.digest), checked every 15 minutes. It reads the notes
of deals that changed, then sends each AE one list, once a day from 06:00 PT, where the schedule's allowed.
"""
from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.meddpicc.meddpicc_morning", bind=True, soft_time_limit=900, time_limit=960)
def meddpicc_morning(self) -> dict:
    return _run_async_task(_morning())


async def _morning() -> dict:
    from app.database import task_session
    from gtm.modules.meddpicc import digest
    from gtm.modules.sourcing.runs import schedule_allowed
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        return await digest.morning(session, utc_now_naive(), allowed=schedule_allowed())
