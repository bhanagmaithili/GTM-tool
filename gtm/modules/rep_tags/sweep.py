"""A deactivated rep's private tags stay 30 days, then go; shared tags stay (R13, Rakesh 14 Nov 2026). Cheap, so it runs once an hour inside the minute tick."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.rep_tags.models import TagRecord as T
from gtm.platform.config import get_settings
from gtm.platform.identity import UserRecord

KEEP = timedelta(days=30)


async def run(session: AsyncSession, now: datetime, *, every_hour: bool = True) -> int:
    """Marks private tags whose owner is deactivated, unmarks those whose owner came back, and removes those marked for 30 days. Returns how many it removed."""
    if every_hour and now.minute != 7:
        return 0
    if not get_settings().rep_tags_cleanup_enabled:
        return 0  # Off until Rakesh says so: it deletes data.
    gone = select(UserRecord.id).where(UserRecord.is_active.is_(False))
    await session.execute(update(T).where(T.shared.is_(False), T.orphaned_at.is_(None), T.owner_id.in_(gone)).values(orphaned_at=now))
    await session.execute(update(T).where(T.orphaned_at.is_not(None), T.owner_id.not_in(gone)).values(orphaned_at=None))
    removed = (await session.execute(delete(T).where(T.shared.is_(False), T.orphaned_at < now - KEEP))).rowcount or 0
    await session.commit()
    return removed
