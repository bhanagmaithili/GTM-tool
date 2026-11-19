"""Where a tile's number comes from when it is not typed on the tile: the latest outside-tool value, the asset metrics uploads, the ads exports.

Applied in memory only: the rows are detached first, so a computed value is never flushed back onto the tile.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)
COMPUTED = frozenset({"metric", "asset_metric", "ads_spend", "crm_record"})
DEFAULT_WINDOW = 30


async def _metric(session: AsyncSession, tile: TileRecord) -> tuple[Decimal, str, datetime] | None:
    if not tile.source_ref:
        return None
    row = await session.scalar(select(MetricValueRecord).where(MetricValueRecord.metric_key == tile.source_ref).order_by(MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()).limit(1))
    return (row.value, row.source, row.as_of) if row else None


async def _scoped_asset_metric(session: AsyncSession, tile: TileRecord, metric: str, kind: str, value: str | None) -> tuple[Decimal | None, str, datetime | None]:
    """One metric summed over a scope of assets (a channel's pages), for the LATEST synced week, as of that week's Sunday. No scoped week yet is no value and says why, never zero."""
    from gtm.modules.marketing_plan import page_scope

    ga4 = metric in page_scope.GA4_METRICS  # ga4_sessions / ga4_key_events read the GA4 rows the Google sync keeps per page; every other key reads as before
    stored, source = (page_scope.GA4_METRICS[metric], "ga4") if ga4 else (metric, None)
    reason, label = (page_scope.GA4_REASON, "GA4") if ga4 else (page_scope.REASON, "Search Console")
    assets = await page_scope.scoped_assets(session, kind, value)
    if not assets:
        return None, reason, None
    ids = [a.id for a in assets]
    week = await page_scope.latest_week(session, stored, ids, source)
    if week is None:
        return None, reason, None
    query = select(func.coalesce(func.sum(AssetMetric.value), 0)).where(AssetMetric.metric == stored, AssetMetric.asset_id.in_(ids), AssetMetric.week_start == week)
    if source:
        query = query.where(AssetMetric.source == source)
    total = await session.scalar(query)
    end = page_scope.sunday(week)
    return Decimal(total), f"{label}, {stored.replace('_', ' ')}, week of {week:%-d} to {end:%-d %b}, {len(ids)} pages", datetime(end.year, end.month, end.day)


async def _asset_metric(session: AsyncSession, tile: TileRecord) -> tuple[Decimal | None, str, datetime | None] | None:
    if not tile.source_ref:
        return None
    from gtm.modules.marketing_plan import page_scope

    metric, kind, value = page_scope.split_ref(tile.source_ref)
    if kind is not None:
        return await _scoped_asset_metric(session, tile, metric, kind, value)
    since = (utc_now_naive() - timedelta(days=tile.window_days or DEFAULT_WINDOW)).date()
    total, last = (await session.execute(select(func.sum(AssetMetric.value), func.max(AssetMetric.week_start)).where(AssetMetric.metric == tile.source_ref, AssetMetric.asset_id.is_not(None), AssetMetric.week_start >= since))).one()
    if total is None:
        return None
    return total, f"Asset metrics uploads (per asset): {tile.source_ref}, last {tile.window_days or DEFAULT_WINDOW} days", datetime(last.year, last.month, last.day)


async def _ads_spend(session: AsyncSession, tile: TileRecord) -> tuple[Decimal, str, datetime] | None:
    since = (utc_now_naive() - timedelta(days=tile.window_days or DEFAULT_WINDOW)).date()
    query = select(AdExportRecord).where(AdExportRecord.period_to >= since).order_by(AdExportRecord.period_to)
    if tile.source_ref:
        query = query.where(AdExportRecord.platform == tile.source_ref.strip().lower())
    rows = (await session.scalars(query)).all()
    totals: dict[str, Decimal] = {}
    for row in rows:
        for currency, b in (row.totals or {}).get("by_currency", {}).items():
            totals[currency] = totals.get(currency, Decimal(0)) + Decimal(str(b.get("spend", 0)))
    if len(totals) != 1:
        return None  # nothing yet, or several currencies: never summed across currencies
    (currency, spend), last = next(iter(totals.items())), rows[-1].period_to
    return spend, f"Ads exports ({currency}), last {tile.window_days or DEFAULT_WINDOW} days", datetime(last.year, last.month, last.day)


async def _crm_record(session: AsyncSession, tile: TileRecord) -> tuple[Decimal, str, datetime] | None:
    from gtm.modules.marketing_plan import crm_readers

    return await crm_readers.read(session, tile)


_READERS = {"metric": _metric, "asset_metric": _asset_metric, "ads_spend": _ads_spend, "crm_record": _crm_record}


_WHY_PREFIX = (
    ("search_console_", "the Google sync has not written it yet (it needs the Google switch on, then the Tuesday sync, which reads the last finished week)"),
    ("ga4_", "the Google sync has not written it yet (it needs the Google switch on, then the Tuesday sync, which reads the last finished week)"),
    ("beacontrack_", "BeaconTrack has no feed here yet; the number comes in by CSV import on the Control panel, so none has been imported"),
    ("linkedin_", "the LinkedIn numbers have not been imported yet (CSV import) and no feed is connected"),
    ("review_", "nobody has typed it on the review-site numbers page yet"),
    ("press_mentions_", "nobody has typed it on the Press targets page yet"),
    ("community_answers_", "the community answer counts have not been computed yet"),
    ("reddit_", "the Google sync has not written it yet"),
)


def why_empty(tile: TileRecord) -> str:
    """Plain words for why a computed tile has no value: it is never shown as zero when there is nothing to count."""
    ref, days = tile.source_ref or "", tile.window_days or DEFAULT_WINDOW
    if tile.source_kind == "metric":
        why = next((t for p, t in _WHY_PREFIX if ref.startswith(p)), "no number has been synced, imported or typed for it yet")
        return f"No data yet: {why}."
    if tile.source_kind == "asset_metric":
        return f"No data yet: no per-asset numbers uploaded in the last {days} days."
    if tile.source_kind == "ads_spend":
        return f"No data yet: no ads export covers the last {days} days, or the exports are in more than one currency."
    return "No data yet: the CRM has nothing to work this out from, and a count that cannot be worked out is never shown as zero."


async def apply(session: AsyncSession, tiles: list[TileRecord]) -> None:
    """Fill value, source and as-of on the tiles that read another table. A tile with nothing to read shows no value, not a stale typed one."""
    for tile in tiles:
        reader = _READERS.get(tile.source_kind)
        if reader is None:
            continue
        try:
            found = await reader(session, tile)
        except Exception:  # a reader that fails shows 'No value yet' and is logged: it never takes the whole page down
            log.exception("tile reader failed for %s (%s)", tile.label, tile.source_ref)
            found = None
            failed = True
        else:
            failed = False
        session.expunge(tile)
        tile.value, tile.value_source, tile.value_as_of = found if found else (None, "It could not be read just now; the error is logged." if failed else why_empty(tile), None)  # an empty tile says why in plain words; the card shows it under 'No value yet'
