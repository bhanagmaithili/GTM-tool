"""The morning build of the conversion events (gtm.modules.platform_sends): 09:00 IST, a row is made for every stage a paid-channel person has reached since the last build, for a person to review. It sends nothing: Send is a person's click."""

from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

import gtm.app  # noqa: E402,F401  (every table must be known before a write, as in the tool sync)

logger = logging.getLogger(__name__)


async def _build() -> dict:
    from app.database import task_session
    from gtm.modules.platform_sends import service
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        added = await service.build(session, utc_now_naive())
        await session.commit()
        return {"status": "ok", "added": added}


async def _nudges() -> dict:
    from app.database import task_session
    from gtm.modules import demand_nudges
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        told = await demand_nudges.morning(session, utc_now_naive())
        await session.commit()
        return {"status": "ok", "told": told}


@celery_app.task(name="app.tasks.platform_sends.morning_nudges")
def morning_nudges() -> dict:
    """09:15 IST, after the batch is built: tell the people each thing is waiting on, once a day. It tells and changes nothing else."""
    try:
        out = _run_async_task(_nudges())
    except Exception:
        logger.exception("Telling people what is waiting in Demand gen failed")
        return {"status": "error"}
    logger.info("demand gen nudges: %s", out)
    return out


@celery_app.task(name="app.tasks.platform_sends.morning_build")
def morning_build() -> dict:
    try:
        out = _run_async_task(_build())
    except Exception:
        logger.exception("Building the platform events failed")
        return {"status": "error"}
    logger.info("platform events: %s", out)
    return out
