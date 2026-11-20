"""The Google card's "Re-read the last 2 finished weeks now": the SITE numbers only (GA4 and Search Console totals, the named event counts, the review-directory referrals), a few API calls a week.

The per-page pass and the indexing check (which took ~8 minutes a week) stay with the Tuesday job and the backfill. A number someone typed or uploaded is never overwritten (counted as left alone); a re-run replaces only this job's own rows.
One run at a time: a "running" row is saved first; a second press while it is fresh is refused with a plain message, and a row older than STALE_MINUTES (a pod restarted mid-run) is ignored.
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_reporting import GoogleReportError
from gtm.modules.google_sync import service
from gtm.modules.google_sync.models import GoogleSyncRun
from gtm.modules.google_sync.schemas import GoogleSyncRereadResult
from gtm.modules.google_sync.sync import _end, _ga4_extras, _total, _write_site, last_full_week, to_site_rows
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
WEEKS = 2
STALE_MINUTES = 10


async def _site_week(session: AsyncSession, client, week: date) -> tuple[int, int]:
    config = await service.settings_row(session)
    start, end = week, _end(week)
    sc_all = await client.search_analytics(config.gsc_site, start, end, dimensions=[])
    sc_nonbrand = await client.search_analytics(config.gsc_site, start, end, dimensions=[], exclude_query_regex=service.sync.BRAND_REGEX)
    ga_all = await client.ga4_report(config.ga4_property, start, end, dimensions=[], metrics=["sessions", "keyEvents"])
    totals = {
        "search_console_clicks": _total(sc_all, "clicks"), "search_console_nonbrand_clicks": _total(sc_nonbrand, "clicks"), "search_console_impressions": _total(sc_all, "impressions"),
        "search_console_ctr": _total(sc_all, "ctr") * 100, "search_console_avg_position": _total(sc_all, "position"), "ga4_sessions": _total(ga_all, "sessions"), "ga4_key_events": _total(ga_all, "keyEvents"),
    }  # fmt: skip
    totals |= await _ga4_extras(client, config.ga4_property, start, end, config.calculator_event)
    return await _write_site(session, week, to_site_rows(totals))


async def run(session: AsyncSession) -> GoogleSyncRereadResult:
    client, last = await service._need_client(session), last_full_week(datetime.now(UTC).date())
    fresh = utc_now_naive() - timedelta(minutes=STALE_MINUTES)
    busy = await session.scalar(select(GoogleSyncRun.started_at).where(GoogleSyncRun.kind == "manual", GoogleSyncRun.status == "running", GoogleSyncRun.started_at > fresh.replace(tzinfo=UTC)).limit(1))
    if busy is not None:
        raise Unprocessable(f"A re-read is already running (started {busy:%H:%M} UTC). Wait for it to finish; the result shows on this card.")
    marker = GoogleSyncRun(week_start=last, kind="manual", status="running", counts={}, started_at=datetime.now(UTC))
    session.add(marker)
    await session.commit()
    out = GoogleSyncRereadResult(weeks=[], site_rows_written=0, site_rows_skipped_manual=0, page_rows_written=0, page_rows_skipped_manual=0)
    try:
        for week in sorted(last - timedelta(weeks=i) for i in range(WEEKS)):
            started = datetime.now(UTC)
            try:
                written, skipped = await _site_week(session, client, week)
            except GoogleReportError as error:
                await session.rollback()
                out.failed = str(error)
            except Exception:  # noqa: BLE001 - recorded and handed to a person, not hidden
                logger.exception("Google re-read failed for the week of %s", week)
                await session.rollback()
                out.failed = "The re-read stopped with an error. Ask an admin to check Settings > Integrations."
            else:
                await service._record(session, week, "manual", "ok", started, {"site_rows_written": written, "site_rows_skipped_manual": skipped})
                out.weeks.append(week)
                out.site_rows_written, out.site_rows_skipped_manual = out.site_rows_written + written, out.site_rows_skipped_manual + skipped
                await session.commit()
                continue
            await service._record(session, week, "manual", "failed", started, error=out.failed)
            await service._failure_task(session, week, out.failed, utc_now_naive())
            await session.commit()
            break
    finally:
        await session.execute(delete(GoogleSyncRun).where(GoogleSyncRun.id == marker.id))
        await session.commit()
    return out
