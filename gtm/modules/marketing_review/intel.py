"""The two sections that wait on the Marketing Intelligence agent (X-8): each channel's backlog and what it suggested against what was accepted.

Their tables are not on this base. Each read asks whether the table exists and says "Not available yet" when it doesn't, so the page never errors; when X-8 lands the two
queries below are the only place to fill in (a channel's accepted and rejected items, and its suggestions against what was accepted).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_review.schemas import BacklogCounts, SuggestionCounts, Unavailable

BACKLOG_TABLE = "mp_backlog_item"  # X-8: the channel backlog (not on this base)
NOT_YET = "Not available yet: the intelligence agent's backlog is not built."


async def _exists(session: AsyncSession, table: str) -> bool:
    return bool(await session.scalar(text("select to_regclass(:name) is not null"), {"name": f"public.{table}"}))


async def backlog(session: AsyncSession, channel_name: str, start: datetime, end: datetime) -> BacklogCounts | Unavailable:
    if not await _exists(session, BACKLOG_TABLE):
        return Unavailable(why=NOT_YET)
    return Unavailable(why="Not available yet: the backlog table is there but this page is not wired to it.")  # TODO(X-8): count accepted / rejected in [start, end) and running_low for the channel


async def suggestions(session: AsyncSession, channel_name: str, start: datetime, end: datetime) -> SuggestionCounts | Unavailable:
    if not await _exists(session, BACKLOG_TABLE):
        return Unavailable(why=NOT_YET)
    return Unavailable(why="Not available yet: the backlog table is there but this page is not wired to it.")  # TODO(X-8): suggested vs accepted in [start, end)
