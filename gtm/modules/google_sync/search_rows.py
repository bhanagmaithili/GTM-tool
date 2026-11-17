"""Search rows for the Marketing agent's idea slot (X-8): how each of our own pages did in Google Search over the last weeks against the weeks before, read-only.

The data is what the weekly Google sync already wrote per page into ``asset_metrics`` (source ``search_console``: clicks, impressions, ctr, position), joined to ``marketing_assets``
for the page's title and address. Page level only: Google sync stores no query text. Counts, titles and addresses of OUR pages only; no person is in it.

Nothing is invented: until the register holds pages with an address that the sync could match, there are no rows, and ``search_rows`` is an empty list (never an error) while
``has_search_data`` says False, so the backlog run can say "no search data yet".
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord

SOURCE = "search_console"
MAX_PAGES = 40
DEFAULT_WEEKS = 4


def _last_full_monday(today: date) -> date:
    """The Monday of the last finished Mon-Sun week (the sync's own rule)."""
    return today - timedelta(days=today.weekday() + 7)


async def has_search_data(session: AsyncSession) -> bool:
    """Whether any page of the register has Search Console numbers at all (what the backlog run says 'no search data yet' about)."""
    found = await session.scalar(
        select(AssetMetric.id)
        .join(AssetRecord, AssetRecord.id == AssetMetric.asset_id)
        .where(AssetMetric.source == SOURCE, AssetRecord.url.is_not(None))
        .limit(1)
    )
    return found is not None


async def search_rows(session: AsyncSession, weeks: int = DEFAULT_WEEKS, *, today: date | None = None, limit: int = MAX_PAGES) -> list[dict[str, Any]]:
    """Per page, the last ``weeks`` finished weeks against the ``weeks`` before: ``{url, title, clicks, impressions, ctr, position, clicks_prev, impressions_prev, change_pct}``.

    ``change_pct`` is the change in clicks as a percent of the earlier clicks (None when there were none before). Ranked by the size of the change in clicks, then by impressions; at most
    ``limit`` pages (40). A page with no impressions in either period is left out. An empty list when there is nothing to read.
    """
    weeks = max(1, min(int(weeks), 12))
    last = _last_full_monday(today or datetime.now(timezone.utc).date())
    recent_from = last - timedelta(weeks=weeks - 1)
    earlier_from = recent_from - timedelta(weeks=weeks)
    rows = (
        await session.execute(
            select(AssetMetric.asset_id, AssetMetric.week_start, AssetMetric.metric, AssetMetric.value)
            .join(AssetRecord, AssetRecord.id == AssetMetric.asset_id)
            .where(AssetMetric.source == SOURCE, AssetMetric.week_start >= earlier_from, AssetMetric.week_start <= last, AssetRecord.url.is_not(None))
        )
    ).all()
    if not rows:
        return []

    # per page and period: clicks and impressions add up; position is weighted by the impressions of its week
    clicks: dict[tuple, float] = defaultdict(float)
    impressions: dict[tuple, float] = defaultdict(float)
    weighted_position: dict[tuple, float] = defaultdict(float)
    per_week: dict[tuple, dict[str, float]] = defaultdict(dict)
    for asset_id, week, metric, value in rows:
        per_week[(asset_id, week)][metric] = float(value)
    for (asset_id, week), got in per_week.items():
        period = "recent" if week >= recent_from else "earlier"
        key = (asset_id, period)
        clicks[key] += got.get("clicks", 0.0)
        impressions[key] += got.get("impressions", 0.0)
        weighted_position[key] += got.get("position", 0.0) * got.get("impressions", 0.0)

    ids = {asset_id for asset_id, _ in clicks}
    assets = {a.id: a for a in (await session.scalars(select(AssetRecord).where(AssetRecord.id.in_(ids)))).all()}
    out: list[dict[str, Any]] = []
    for asset_id in ids:
        asset = assets.get(asset_id)
        if asset is None or not asset.url:
            continue
        now_c, now_i = clicks[(asset_id, "recent")], impressions[(asset_id, "recent")]
        then_c, then_i = clicks[(asset_id, "earlier")], impressions[(asset_id, "earlier")]
        if now_i <= 0 and then_i <= 0:
            continue
        out.append({
            "url": asset.url, "title": asset.title, "clicks": int(round(now_c)), "impressions": int(round(now_i)),
            "ctr": round(now_c / now_i, 4) if now_i else 0.0,
            "position": round(weighted_position[(asset_id, "recent")] / now_i, 1) if now_i else 0.0,
            "clicks_prev": int(round(then_c)), "impressions_prev": int(round(then_i)),
            "change_pct": round((now_c - then_c) / then_c * 100, 1) if then_c else None,
        })  # fmt: skip
    out.sort(key=lambda r: (-abs(r["clicks"] - r["clicks_prev"]), -r["impressions"], r["url"]))
    return out[: max(1, min(int(limit), MAX_PAGES))]
