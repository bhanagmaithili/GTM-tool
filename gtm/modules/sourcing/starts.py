"""Start what's queued between the regular ticks, so the next run goes as soon as there's room."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing import pacing, runs
from gtm.platform.types import utc_now_naive


async def start_queued(session: AsyncSession, now: datetime | None = None) -> int:
    current = now or utc_now_naive()
    client = runs.studio_client()
    await pacing.hold_over_limit(session, current)
    return await runs._each(session, "queued", lambda run: runs._start(session, run, client, current), due_by=current)
