"""A5-4: is each asset's page indexed? Search Console URL Inspection (read only), a rotating batch per run, into the metric store.

Per asset: ``indexed`` (1 or 0, source search_console, the week of the run). Site: ``search_console_indexed_share`` (percent of the pages checked this run that Google
lists). Google allows about 2,000 inspections a day per site, so a run checks at most BATCH assets, the ones checked longest ago first. Pages that are not assets
(the rest of the sitemap) are not checked: the asset register is the list. A quota answer (429) stops the run quietly; the rest is checked next week.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_reporting import GoogleReportError, ReportingClient
from gtm.modules.google_sync.sync import GA4_TEXT, SC_SOURCE, SC_TEXT, SYNC_NOTE, _write_pages, _write_site  # noqa: F401
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.google_sync.matcher import page_key
from gtm.modules.google_sync.models import SITE_HOST
from gtm.modules.marketing_assets.models import AssetRecord

ACCESS_STREAK = (
    3  # access refusals in a row, with no URL inspected yet, that mean the account itself cannot inspect this property
)
BATCH = 150


ERROR_METRIC = (
    "index_check_error"  # a URL Google would not inspect: recorded as checked this week so it does not lead every batch
)


async def check_indexing(
    session: AsyncSession, client: ReportingClient, site: str, week: date, *, dry_run: bool
) -> dict[str, Any]:
    """Inspect the site's assets checked longest ago. Only URLs on the site's own host are inspected (LinkedIn posts, videos and other off-site assets are not in this property).
    A URL that fails is that URL's failure only: it is counted, recorded as checked, and the rest go on. A real permission problem still shows: it raises when 3 URLs are refused for access and none was inspected,
    or when every URL of a small batch was refused. One refused URL among inspected ones is only that URL's skip, whatever order the assets come in. Returns counts; a dry run keeps nothing."""
    last = (
        select(AssetMetric.asset_id, func.max(AssetMetric.week_start).label("seen"))
        .where(AssetMetric.source == SC_SOURCE, AssetMetric.metric.in_(("indexed", ERROR_METRIC)))
        .group_by(AssetMetric.asset_id)
        .subquery()
    )
    candidates = (
        await session.execute(
            select(AssetRecord.id, AssetRecord.url)
            .outerjoin(last, last.c.asset_id == AssetRecord.id)
            .where(AssetRecord.url.is_not(None))
            .order_by(last.c.seen.asc().nulls_first(), AssetRecord.id)
        )
    ).all()
    on_site = [(i, u) for i, u in candidates if page_key(u, SITE_HOST) is not None]
    rows = on_site[:BATCH]
    entries, indexed, checked, skipped_errors, stopped, refused = [], 0, 0, 0, None, None
    for asset_id, url in rows:
        try:
            result = await client.inspect_url(site, url)
        except GoogleReportError as error:
            if error.status == 429:
                stopped = "Google's daily inspection limit was reached; the rest is checked next week."
                break
            if error.access and not checked:
                refused = refused or error
                if skipped_errors + 1 >= ACCESS_STREAK:
                    raise refused  # several refusals and not one success: the account cannot inspect this property at all
            skipped_errors += 1
            entries.append(_entry(asset_id, week, ERROR_METRIC, 1))
            continue
        checked += 1
        ok = str(result.get("verdict") or "").upper() == "PASS"
        indexed += ok
        entries.append(_entry(asset_id, week, "indexed", int(ok)))
    if refused is not None and not checked:
        raise refused  # every URL of a small batch was refused and none was inspected: a real permission problem, not one bad URL
    nested = await session.begin_nested()
    written, skipped = await _write_pages(session, entries)
    share = indexed / checked * 100 if checked else None
    if share is not None:
        await _write_site(session, week, [("search_console_indexed_share", share, "percent", SC_TEXT)])
    await (nested.rollback() if dry_run else nested.commit())
    return {
        "checked": checked,
        "indexed": indexed,
        "written": written,
        "skipped_manual": skipped,
        "skipped_errors": skipped_errors,
        "off_site": len(candidates) - len(on_site),
        "stopped": stopped,
    }


def _entry(asset_id: Any, week: date, metric: str, value: int) -> dict[str, Any]:
    return {
        "asset_id": asset_id,
        "author_id": None,
        "week_start": week,
        "source": SC_SOURCE,
        "metric": metric,
        "value": Decimal(value),
        "note": SYNC_NOTE,
    }
