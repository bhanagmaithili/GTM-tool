"""The period every number covers, worked out the way the classic analytics do (app/api/v1/endpoints/analytics.py).

Days are days in the workspace's time zone: "last N days" counts today as day
one, a custom range runs from the first day's midnight to the midnight after
the last, and nothing reaches back more than three years. The comparison
period is the same length, immediately before.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.tables import settings
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

MAX_DAYS = 1096


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    @property
    def previous(self) -> Window:
        return Window(self.start - (self.end - self.start), self.start)

    def __contains__(self, moment: datetime | None) -> bool:
        return moment is not None and self.start <= moment < self.end


async def analytics_settings(session: AsyncSession) -> dict:
    raw = await session.scalar(select(settings.c.analytics_settings).where(settings.c.id == 1))
    return raw if isinstance(raw, dict) else {}


def zone(config: dict) -> ZoneInfo:
    try:
        return ZoneInfo(str(config.get("workspace_timezone") or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def zone_for(config: dict, tz: str | None) -> ZoneInfo:
    """The viewer's own zone when one is named and real, else the workspace's. Only the Sales review asks for it (S-1.8): every other screen counts days in the workspace's zone."""
    if tz:
        try:
            return ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            pass
    return zone(config)


def midnight(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)


def resolve(window_days: int, from_date: date | None, to_date: date | None, tz: ZoneInfo, now: datetime | None = None) -> Window:
    now = now or utc_now_naive()
    today = now.replace(tzinfo=timezone.utc).astimezone(tz).date()
    start = midnight(from_date, tz) if from_date else midnight(today - timedelta(days=max(window_days, 1) - 1), tz)
    end = midnight(to_date + timedelta(days=1), tz) if to_date else now
    if end <= start:
        raise Unprocessable("The period ends before it starts.")
    last_day = (end - timedelta(microseconds=1)).replace(tzinfo=timezone.utc).astimezone(tz).date()
    return Window(max(start, midnight(last_day - timedelta(days=MAX_DAYS - 1), tz)), end)
