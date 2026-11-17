"""The tool connections' daily job (gtm.modules.tool_sync): 06:00 IST, each enabled tool's latest period (weekly tools on Tuesdays). Does nothing for a tool that is off. Tools are only read."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

# A Celery worker only imports the models its tasks name, but these syncs write rows whose foreign keys point at other tables (mp_metric_value -> mp_motion, asset_metrics -> marketing_assets, users).
# Without every table known, the first write fails with NoReferencedTableError (the first live Brevo run, 17 Nov). The tools do the same.
import gtm.app  # noqa: E402,F401

logger = logging.getLogger(__name__)


async def _daily() -> dict:
    from app.database import task_session
    from gtm.modules.tool_sync import service

    async with task_session() as session:
        return await service.scheduled(session, datetime.now(UTC).date())


@celery_app.task(name="app.tasks.tool_sync.daily_sync")
def daily_sync() -> dict:
    try:
        out = _run_async_task(_daily())
    except Exception:
        logger.exception("Tool sync failed")
        return {"status": "error"}
    logger.info("tool sync: %s", out)
    return out
