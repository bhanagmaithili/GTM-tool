"""
Celery task: the LinkedIn post store's tick (gtm.modules.linkedin_watch.tick), every minute. It looks new posts up in the CRM and sends
waiting ones to the Intent Tracking Agent. It sends nothing until an admin switches that agent's slot on in Settings → Agents & Workflows.
"""
from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(name="app.tasks.linkedin_posts.linkedin_posts_tick", bind=True, soft_time_limit=120, time_limit=180)
def linkedin_posts_tick(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.linkedin_watch import tick
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        return await tick.run(session, utc_now_naive())
