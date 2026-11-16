"""Celery task: daily, ask for every post-event review whose day (five days after the event was Done) has come. Skipped quietly while the events.review slot is off."""

from __future__ import annotations

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task


@celery_app.task(
    name="app.tasks.event_post_review.ask_post_event_reviews", bind=True, soft_time_limit=240, time_limit=300
)
def ask_post_event_reviews(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.events import post_review
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        out = await post_review.ask_due(session, utc_now_naive())
        await session.commit()
        return out
