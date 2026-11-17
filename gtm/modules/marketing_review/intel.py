"""The two sections fed by the Marketing Intelligence agent's backlog (X-8): each channel's backlog and what the agent suggested against what was accepted.

Read with plain SQL against the backlog tables (marketing_backlog_items), so this page has no import from that module and still works on a base without it: each read first
asks whether the table exists and says "Not available yet" when it doesn't, so the page never errors.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_review.schemas import BacklogCounts, SuggestionCounts, MarketingReviewUnavailable

BACKLOG_TABLE = "marketing_backlog_items"  # X-8: the channel backlog (status suggested | accepted | scheduled | done | rejected; source agent | person)
NOT_YET = "Not available yet: the intelligence agent's backlog is not built."
LOW_WATER = 2  # the backlog's own "running low" line (marketing_backlog.service.LOW_WATER): fewer than this many Accepted items waiting for a run


async def _exists(session: AsyncSession, table: str) -> bool:
    return bool(await session.scalar(text("select to_regclass(:name) is not null"), {"name": f"public.{table}"}))


async def _count(session: AsyncSession, where: str, **params: object) -> int:
    return int(await session.scalar(text(f"select count(*) from {BACKLOG_TABLE} where {where}"), params) or 0)  # noqa: S608  (the table name is a constant above)


async def backlog(session: AsyncSession, channel_id: uuid.UUID, start: datetime, end: datetime) -> BacklogCounts | MarketingReviewUnavailable:
    """Accepted and rejected in [start, end) for the channel, and whether the Accepted items waiting for a run are running low."""
    if not await _exists(session, BACKLOG_TABLE):
        return MarketingReviewUnavailable(why=NOT_YET)
    window = {"channel": channel_id, "start": start, "end": end}
    accepted = await _count(session, "channel_id = :channel and accepted_at >= :start and accepted_at < :end", **window)
    rejected = await _count(session, "channel_id = :channel and status = 'rejected' and updated_at >= :start and updated_at < :end", **window)
    waiting = await _count(session, "channel_id = :channel and status = 'accepted'", channel=channel_id)
    return BacklogCounts(accepted=accepted, rejected=rejected, running_low=waiting < LOW_WATER)


async def suggestions(session: AsyncSession, channel_id: uuid.UUID, start: datetime, end: datetime) -> SuggestionCounts | MarketingReviewUnavailable:
    """What the intelligence agent suggested in [start, end) against how many of those were accepted (by now)."""
    if not await _exists(session, BACKLOG_TABLE):
        return MarketingReviewUnavailable(why=NOT_YET)
    window = {"channel": channel_id, "start": start, "end": end}
    suggested = await _count(session, "channel_id = :channel and source = 'agent' and created_at >= :start and created_at < :end", **window)
    accepted = await _count(session, "channel_id = :channel and source = 'agent' and created_at >= :start and created_at < :end and accepted_at is not null", **window)
    return SuggestionCounts(suggested=suggested, accepted=accepted)
