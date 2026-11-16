"""Beat-scheduled start of Marketing audits that are due (daily, weekly, monthly). Hourly; behind the audit switch, which ships OFF."""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


async def _run() -> dict:
    from gtm.modules.marketing_plan import audits_schedule
    from gtm.platform.db import get_session_factory  # noqa: PLC0415

    async with get_session_factory()() as session:
        return {"started": await audits_schedule.run_due(session)}


@celery_app.task(name="app.tasks.marketing_audits.start_due_marketing_audits", bind=True, max_retries=1, default_retry_delay=300)
def start_due_marketing_audits(self) -> dict:
    try:
        return _run_async_task(_run())
    except Exception:
        logger.exception("marketing audit schedule run failed")
        raise
