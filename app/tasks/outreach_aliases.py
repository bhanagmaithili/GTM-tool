"""Finding reps' send-as aliases (gtm.modules.outreach.alias_find): once a day for everyone, and at once when someone connects or
reconnects their mailbox. A found alias sends nothing until the rep turns it on."""
from __future__ import annotations

import logging
from datetime import datetime

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


async def _find(user_id: str | None) -> dict:
    from uuid import UUID

    from app.database import AsyncSessionLocal
    from gtm.integrations.gmail import gmail_client
    from gtm.modules.outreach import alias_find

    async with AsyncSessionLocal() as session:
        if user_id:
            counts = await alias_find.find(session, UUID(user_id), gmail_client(), datetime.utcnow())
            await session.commit()
        else:
            counts = await alias_find.find_everyone(session, gmail_client(), datetime.utcnow())
    logger.info("alias auto-find (%s): %s", user_id or "everyone", dict(counts))
    return {"status": "ok", **counts}


@celery_app.task(name="app.tasks.outreach_aliases.find_aliases")
def find_aliases(user_id: str | None = None) -> dict:
    try:
        return _run_async_task(_find(user_id))
    except Exception:
        logger.exception("Alias auto-find failed")
        return {"status": "error"}
