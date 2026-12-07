"""The lead scoring nightly pass (gtm.modules.lead_scoring): 00:00 IST, every real lead of the last six months is scored again, because the points an activity earns fade with its age. It only sets bands; it sends nothing and changes no lead's status."""

from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

import gtm.app  # noqa: E402,F401  (every table must be known before a write, as in the tool sync)

logger = logging.getLogger(__name__)


async def _nightly() -> dict:
    from app.database import task_session
    from gtm.modules.lead_scoring import service
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        scored = await service.score_recent(session, utc_now_naive())
        await session.commit()
        return {"status": "ok", "scored": scored}


@celery_app.task(name="app.tasks.lead_scoring.nightly_score")
def nightly_score() -> dict:
    try:
        out = _run_async_task(_nightly())
    except Exception:
        logger.exception("Lead scoring failed")
        return {"status": "error"}
    logger.info("lead scoring: %s", out)
    return out
