"""What several migration tests need."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.migration import service, starts
from gtm.modules.migration.models import MigrationJobRecord
from gtm.platform.auth import Actor


async def everything_started(session: AsyncSession, admin: Actor, now: datetime) -> None:
    """As if the existing data were in, and Rakesh had clicked all three buttons."""
    job = await session.get(MigrationJobRecord, "M2b")
    job.status, job.started_at, job.finished_at = "done", now - timedelta(days=2), now - timedelta(days=2)
    state = await service.settings_of(session)
    for which, _, _ in starts.BUTTONS:
        starts.mark_started(state, which, admin.user_id, now)
    await session.commit()
