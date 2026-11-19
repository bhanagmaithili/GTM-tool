"""Celery task: the weekly ask for backlog ideas (X-8). Does nothing while the Studio slot ``marketing.intel_suggest`` is OFF (its default): the first query ends it.

When the slot is on it queues one Studio run per Marketing plan channel not asked in the last 6 days (at most 10 per pass). The agent's answer only ever adds Suggested items for a channel's owner to
accept or reject; nothing is auto-accepted, sent or posted.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.marketing_backlog.ask_for_ideas", bind=True, soft_time_limit=100, time_limit=120)
def ask_for_ideas(self) -> dict:
    return _run_async_task(_tick())


async def _tick() -> dict:
    from app.database import task_session
    from gtm.modules.marketing_backlog import intel
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        queued = await intel.weekly(session, utc_now_naive())
        await session.commit()
        return {"queued": queued}


@celery_app.task(name="app.tasks.marketing_backlog.suggest_seo_ideas", bind=True, soft_time_limit=100, time_limit=120)
def suggest_seo_ideas(self) -> dict:
    """Weekly: refresh / fix / AI-answer-gap ideas from Search Console and the audits (a CRM rule: no agent, no spend). Only adds Suggested items; a person accepts or rejects."""
    return _run_async_task(_seo())


async def _seo() -> dict:
    from app.database import task_session
    from gtm.modules.marketing_backlog import seo_ideas
    from gtm.platform.types import utc_now_naive

    async with task_session() as session:
        made = await seo_ideas.run(session, utc_now_naive())
        await session.commit()
        return made
