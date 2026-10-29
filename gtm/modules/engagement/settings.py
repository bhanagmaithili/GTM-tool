"""The workspace's engagement thresholds (Settings → Pipeline), kept beside the stall thresholds in analytics_settings."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from sqlalchemy import JSON, Integer, column, insert, select, table, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.engagement.summary import Thresholds

KEY = "engagement_thresholds"
_workspace = table("workspace_settings", column("id", Integer), column("analytics_settings", JSON))


async def _analytics(session: AsyncSession) -> dict[str, Any] | None:
    raw = await session.scalar(select(_workspace.c.analytics_settings).where(_workspace.c.id == 1))
    return dict(raw) if isinstance(raw, dict) else None


async def thresholds(session: AsyncSession) -> Thresholds:
    return Thresholds.from_settings((await _analytics(session) or {}).get(KEY))


async def save(session: AsyncSession, values: dict[str, int]) -> Thresholds:
    """Replace the thresholds; the row's other analytics settings stay as they are."""
    chosen = Thresholds.from_settings(values)
    row = (await session.execute(select(_workspace.c.analytics_settings).where(_workspace.c.id == 1))).first()
    if row is None:
        await session.execute(insert(_workspace).values(id=1, analytics_settings={KEY: asdict(chosen)}))
    else:
        current = dict(row.analytics_settings) if isinstance(row.analytics_settings, dict) else {}
        await session.execute(update(_workspace).where(_workspace.c.id == 1).values(analytics_settings={**current, KEY: asdict(chosen)}))
    await session.commit()
    return chosen
