"""search_gaps: how our own pages did in Google Search, ``search_rows`` [{url, title, clicks, impressions, ctr, position, week, clicks_prev, impressions_prev, change_pct}], top 40 by impressions.

Page level only: the Google sync stores no query text (query-level rows come with the CF-3 sync), so no query is sent. ``week`` is the Monday of the last finished week the numbers run to (the figures cover the last 4 finished weeks).
Nothing synced yet: skipped with a plain reason.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.google_sync import search_rows

CAP = 40


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    rows = await search_rows.search_rows(session, limit=search_rows.MAX_PAGES)
    if not rows:
        return {}, "No data yet: Google Search Console not synced (query-level rows come with the CF-3 sync)."
    week = search_rows._last_full_monday(datetime.now(timezone.utc).date()).isoformat()
    rows = sorted(rows, key=lambda r: (-r["impressions"], r["url"]))[:CAP]
    return {"search_rows": [{**r, "week": week} for r in rows]}, None
