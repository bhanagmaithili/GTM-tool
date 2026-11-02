"""
Celery task: ask someone when something happens on an account they've decided about, and fill an empty owner from a new deal.

Hourly. The rules live in the rebuilt app (gtm.modules.accounts.upkeep). It never changes a person's decision.
"""
from __future__ import annotations

import logging
from datetime import datetime

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.account_upkeep.run_account_upkeep", bind=True, soft_time_limit=300, time_limit=360)
def run_account_upkeep(self) -> dict:
    return _run_async_task(_run())


async def _run() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from gtm.modules.accounts import upkeep

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with SessionLocal() as session:
            done = await upkeep.run(session, datetime.utcnow())
            await session.commit()
        logger.info("account_upkeep: %s", done)
        return done
    finally:
        await engine.dispose()
