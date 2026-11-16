"""The Google sync's weekly job (gtm.modules.google_sync): Tuesdays 11:00 IST, last week's Search Console and GA4 numbers. Does nothing while the switch is off.
It also looks back 4 weeks for any week that never succeeded. Google is only read."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


async def _weekly() -> dict:
    from app.database import task_session
    from gtm.modules.google_sync import service

    async with task_session() as session:
        return await service.scheduled(session, service.make_client, datetime.now(UTC).date())


@celery_app.task(name="app.tasks.google_sync.weekly_sync")
def weekly_sync() -> dict:
    try:
        out = _run_async_task(_weekly())
    except Exception:
        logger.exception("Google sync failed")
        return {"status": "error"}
    logger.info("google sync: %s", out)
    return out
