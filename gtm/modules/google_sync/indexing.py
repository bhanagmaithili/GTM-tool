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
from gtm.modules.marketing_assets.models import AssetRecord

BATCH = 150


async def check_indexing(
    session: AsyncSession, client: ReportingClient, site: str, week: date, *, dry_run: bool
) -> dict[str, Any]:
    """Inspect the assets checked longest ago. Returns counts; a dry run keeps nothing."""
    last = (
        select(AssetMetric.asset_id, func.max(AssetMetric.week_start).label("seen"))
        .where(AssetMetric.source == SC_SOURCE, AssetMetric.metric == "indexed")
        .group_by(AssetMetric.asset_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(AssetRecord.id, AssetRecord.url)
            .outerjoin(last, last.c.asset_id == AssetRecord.id)
            .where(AssetRecord.url.is_not(None))
            .order_by(last.c.seen.asc().nulls_first(), AssetRecord.id)
            .limit(BATCH)
        )
    ).all()
    entries, indexed, checked, stopped = [], 0, 0, None
    for asset_id, url in rows:
        try:
            result = await client.inspect_url(site, url)
        except GoogleReportError as error:
            if error.status == 429:
                stopped = "Google's daily inspection limit was reached; the rest is checked next week."
                break
            if error.access:
                raise
            continue
        checked += 1
        ok = str(result.get("verdict") or "").upper() == "PASS"
        indexed += ok
        entries.append(
            {
                "asset_id": asset_id,
                "author_id": None,
                "week_start": week,
                "source": SC_SOURCE,
                "metric": "indexed",
                "value": Decimal(int(ok)),
                "note": SYNC_NOTE,
            }
        )
    nested = await session.begin_nested()
    written, skipped = await _write_pages(session, entries)
    share = indexed / checked * 100 if checked else None
    if share is not None:
        await _write_site(session, week, [("search_console_indexed_share", share, "percent", SC_TEXT)])
    await (nested.rollback() if dry_run else nested.commit())
    return {"checked": checked, "indexed": indexed, "written": written, "skipped_manual": skipped, "stopped": stopped}
