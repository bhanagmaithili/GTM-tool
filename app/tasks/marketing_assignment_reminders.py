"""Beat-scheduled sender for the 24h Marketing Inbound "no activity yet" reminder."""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.tasks.marketing_assignment_reminders.send_due_marketing_assignment_reminders",
    bind=True,
    max_retries=1,
    default_retry_delay=120,
)
def send_due_marketing_assignment_reminders(self) -> dict:
    from app.services.marketing_assignment_reminders import send_due_marketing_assignment_reminders as run

    try:
        return _run_async_task(run())
    except Exception:
        logger.exception("marketing assignment reminder run failed")
        raise
