"""CF-3: the queries behind each page, from the same Search Console read as the page numbers (read only, same key, same switch).

Rows are folded onto the page's key (variants of one page add up, ctr is recomputed, position is weighted by impressions) and the top ROWS by impressions of each week are kept.
Reading the week again replaces that week's rows and nothing else. Google gives aggregated queries; no person is in them.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.google_sync.matcher import page_key
from gtm.modules.google_sync.models import SITE_HOST, SearchQueryRow

ROWS = 1000


def fold(rows: list[dict[str, Any]], limit: int = ROWS) -> list[dict[str, Any]]:
    acc: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: {"clicks": 0.0, "impressions": 0.0, "pos": 0.0})
    for row in rows:
        keys = row.get("keys") or []
        key = page_key(keys[0] if keys else None, SITE_HOST)
        query = (keys[1] if len(keys) > 1 else "").strip().lower()[:500]
        if key is None or not query:
            continue
        impressions = float(row.get("impressions") or 0)
        a = acc[(key[:500], query)]
        a["clicks"] += float(row.get("clicks") or 0)
        a["impressions"] += impressions
        a["pos"] += float(row.get("position") or 0) * impressions
    out = [
        {"page_key": k[0], "query": k[1], "clicks": int(round(a["clicks"])), "impressions": int(round(a["impressions"])),
         "ctr": a["clicks"] / a["impressions"] if a["impressions"] else 0.0, "position": a["pos"] / a["impressions"] if a["impressions"] else 0.0}
        for k, a in acc.items()
    ]  # fmt: skip
    out.sort(key=lambda r: (-r["impressions"], -r["clicks"], r["page_key"], r["query"]))
    return out[: max(1, int(limit))]


async def replace_week(session: AsyncSession, week: date, rows: list[dict[str, Any]]) -> int:
    """This week's rows become ``rows``. The caller's savepoint decides whether it stays (a dry run rolls it back)."""
    await session.execute(delete(SearchQueryRow).where(SearchQueryRow.week_start == week))
    session.add_all([SearchQueryRow(week_start=week, **r) for r in rows])
    await session.flush()
    return len(rows)
