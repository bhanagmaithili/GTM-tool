"""The two Recotap switches (rows of marketing_tool_connections, both OFF by default): send the ABM tier with the daily push (C25-2), and the daily Recotap numbers and signals (C25-3).
The push and the feed themselves are the classic app's and the recotap_feed module's; these only read and flip the switches. Reads never insert a row."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.tool_sync.schemas import RecotapFeedStatus, RecotapTierStatus
from gtm.modules.tool_sync.service import peek, row_of

# ---- C25-2: send the ABM tier with the daily Recotap push (a switch only; the push itself is the classic app's) -----------------------------------------


RECOTAP_TIER = "recotap_abm_tier"


async def recotap_tier_status(session: AsyncSession) -> RecotapTierStatus:
    row = await peek(session, RECOTAP_TIER)
    count = await session.scalar(
        text("SELECT count(*) FROM companies WHERE abm_tier IS NOT NULL AND deleted_at IS NULL")
    )
    return RecotapTierStatus(enabled=row.enabled, accounts_with_tier=int(count or 0))


async def set_recotap_tier(session: AsyncSession, enabled: bool) -> RecotapTierStatus:
    (await row_of(session, RECOTAP_TIER)).enabled = enabled
    await session.flush()
    return await recotap_tier_status(session)


# ---- Recotap feed switch: today's Recotap numbers + signals, written only when this is on ---------------------------------------------------------------


RECOTAP_FEED = "recotap_feed"


async def recotap_feed_status(session: AsyncSession) -> RecotapFeedStatus:
    row = await peek(session, RECOTAP_FEED)
    count = await session.scalar(text("SELECT count(*) FROM recotap_accounts WHERE source = 'recotap'"))
    return RecotapFeedStatus(enabled=row.enabled, accounts_pulled=int(count or 0))


async def set_recotap_feed(session: AsyncSession, enabled: bool) -> RecotapFeedStatus:
    (await row_of(session, RECOTAP_FEED)).enabled = enabled
    await session.flush()
    return await recotap_feed_status(session)
