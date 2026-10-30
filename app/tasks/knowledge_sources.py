"""Celery task: keep team knowledge in step with its Google files.

Every 30 minutes, each Google source is checked with the account of whoever added it: a pending one is
fetched, a changed one is fetched again (Drive's modified time says so; an unchanged file isn't
downloaded), and one nobody can open any more says why in Settings → Team knowledge.
"""
from __future__ import annotations

import logging

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.knowledge_sources.resync_knowledge_sources", bind=True, max_retries=0, time_limit=900, soft_time_limit=840)
def resync_knowledge_sources(self) -> dict:
    return _run_async_task(_resync())


async def _resync() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.services.knowledge_sources import resync_all

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    sessions = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with sessions() as session:
            counts = await resync_all(session)
        logger.info("knowledge sources re-synced: %s", counts)
        return counts
    finally:
        await engine.dispose()


@celery_app.task(name="app.tasks.knowledge_sources.read_data_room", bind=True, max_retries=0, time_limit=1800, soft_time_limit=1700)
def read_data_room(self, user_id: str | None = None) -> dict:
    """Read the Data room's sheets and the files they list into team knowledge, for Zippy (every 6 hours, and on request)."""
    return _run_async_task(_read_data_room(user_id))


async def _read_data_room(user_id: str | None) -> dict:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.services.data_room_knowledge import read_data_room as read

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    sessions = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with sessions() as session:
            return await read(session, user_id=UUID(user_id) if user_id else None)
    finally:
        await engine.dispose()
