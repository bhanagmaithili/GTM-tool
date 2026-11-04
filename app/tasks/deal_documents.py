"""Daily: deal email attachments past 180 days lose their stored copy and open from Gmail (spec 53.2, Rakesh 4 Nov).

Until ``DEAL_DOCUMENTS_OFFLOAD`` is on, it only counts what it would take out. A rep's upload is never taken out.
"""
from __future__ import annotations

import logging
from datetime import datetime

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


async def _offload() -> dict:
    from app.config import settings
    from app.database import AsyncSessionLocal
    from gtm.modules.deals import documents

    apply = settings.DEAL_DOCUMENTS_OFFLOAD
    async with AsyncSessionLocal() as session:
        count = await documents.offload(session, datetime.utcnow(), apply=apply)
        await session.commit()
    logger.info("deal documents offload: %s %d files, %d bytes", "took out" if apply else "would take out", count.files, count.bytes)
    return {"status": "ok", "applied": apply, "files": count.files, "bytes": count.bytes}


@celery_app.task(name="app.tasks.deal_documents.offload_old_email_attachments")
def offload_old_email_attachments() -> dict:
    try:
        return _run_async_task(_offload())
    except Exception:
        logger.exception("Deal documents offload failed")
        return {"status": "error"}
