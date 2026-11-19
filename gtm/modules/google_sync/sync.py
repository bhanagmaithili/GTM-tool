"""One Mon-Sun week from Google onto the metric store: fold Search Console and GA4 rows onto pages, match pages to assets, write per page and per site.

A number someone uploaded or typed is never overwritten (manual wins, counted as skipped); a rerun changes only this job's own rows; a dry run does the same reading and
matching and then undoes the writes.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_reporting import ReportingClient
from gtm.modules.google_sync import query_rows
from gtm.modules.google_sync.matcher import page_key
from gtm.modules.google_sync.models import SITE_HOST
from gtm.modules.google_sync.schemas import GoogleSyncUnmatched, GoogleSyncWeek
from gtm.modules.marketing_assets import metrics_parse as mp
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.metrics_service import _address_map, upsert_many
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord

logger = logging.getLogger(__name__)
BRAND_REGEX = r"beacon\.li|beaconli|beacon li|rare bits"  # 'beacon' alone is NOT in it: too broad
SC_SOURCE, GA4_SOURCE = "search_console", "ga4"
SC_TEXT, GA4_TEXT = "Google sync (Search Console)", "Google sync (GA4)"
SYNC_NOTE = "Google sync"
UNMATCHED_SHOWN = 20


# ---- weeks --------------------------------------------------------------------------------------------------------------------------------------------


def last_full_week(today: date) -> date:
    """The Monday of the last finished Mon-Sun week."""
    return mp.week_of(today) - timedelta(weeks=1)


def _end(week: date) -> date:
    return week + timedelta(days=6)


def _as_of(week: date) -> datetime:
    return datetime.combine(_end(week), datetime.min.time())


# ---- folding Google's rows onto pages ------------------------------------------------------------------------------------------------------------------


def _fold_search(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Page key to clicks, impressions, ctr, position: variants of one page add up, ctr is recomputed, position is weighted by impressions."""
    acc: dict[str, dict[str, float]] = defaultdict(lambda: {"clicks": 0.0, "impressions": 0.0, "pos": 0.0})
    for row in rows:
        key = page_key((row.get("keys") or [None])[0], SITE_HOST)
        if key is None:
            continue
        impressions = float(row.get("impressions") or 0)
        a = acc[key]
        a["clicks"] += float(row.get("clicks") or 0)
        a["impressions"] += impressions
        a["pos"] += float(row.get("position") or 0) * impressions
    return {
        k: {
            "clicks": a["clicks"],
            "impressions": a["impressions"],
            "ctr": a["clicks"] / a["impressions"] if a["impressions"] else 0.0,
            "position": a["pos"] / a["impressions"] if a["impressions"] else 0.0,
        }
        for k, a in acc.items()
    }


def _fold_ga4(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    acc: dict[str, dict[str, float]] = defaultdict(lambda: {"sessions": 0.0, "key_events": 0.0})
    for row in rows:
        key = page_key(row.get("landingPage"), SITE_HOST)
        if key is None:
            continue
        acc[key]["sessions"] += float(row.get("sessions") or 0)
        acc[key]["key_events"] += float(row.get("keyEvents") or 0)
    return dict(acc)


def _total(rows: list[dict[str, Any]], field: str) -> float:
    return float(rows[0].get(field) or 0) if rows else 0.0


def _fold_views(rows: list[dict[str, Any]]) -> dict[str, float]:
    """Page key to page views (C28-3: the visits an account's own page got)."""
    acc: dict[str, float] = defaultdict(float)
    for row in rows:
        key = page_key(row.get("pagePath"), SITE_HOST)
        if key is not None:
            acc[key] += float(row.get("screenPageViews") or 0)
    return dict(acc)


CAMPAIGN_ROWS = 30
NO_CAMPAIGN = frozenset({"(not set)", "(direct)", "(organic)", "(referral)", "(data deleted)", ""})


TRACKED_EVENTS = (
    "book_a_demo",
    "generate_lead",
    "roi_calculator_submit",
)  # GA4 event names counted every week as ga4_event_<name>; the Google card's calculator event name is added to these


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:50]


async def _reddit_sessions(client: ReportingClient, prop: str, start: date, end: date) -> float:
    """A7-2 / CF-3: sessions whose source is Reddit (reddit, www.reddit.com, out.reddit.com ...) in the week. A site number, 0 when none."""
    flt = {"filter": {"fieldName": "sessionSource", "stringFilter": {"matchType": "CONTAINS", "value": "reddit", "caseSensitive": False}}}
    rows = await client.ga4_report(prop, start, end, dimensions=["sessionSource"], metrics=["sessions"], dimension_filter=flt)
    return sum(float(r.get("sessions") or 0) for r in rows)


LISTING_HOSTS = {"g2": "g2.com", "capterra": "capterra.com", "gartner": "gartner.com"}  # review directories whose listings send visitors (A10-4); one site number each, ga4_referral_sessions_<site>


async def _listing_sessions(client: ReportingClient, prop: str, start: date, end: date) -> dict[str, float]:
    """A10-4 / CF-3: sessions whose source is a review directory (g2.com, capterra.com, gartner.com ...) in the week. A site number each, a real 0 when GA4 saw none."""
    flt = {"orGroup": {"expressions": [{"filter": {"fieldName": "sessionSource", "stringFilter": {"matchType": "CONTAINS", "value": host, "caseSensitive": False}}} for host in LISTING_HOSTS.values()]}}
    rows = await client.ga4_report(prop, start, end, dimensions=["sessionSource"], metrics=["sessions"], dimension_filter=flt)
    totals = dict.fromkeys(LISTING_HOSTS, 0.0)
    for row in rows:
        source = str(row.get("sessionSource") or "").lower()
        for site, host in LISTING_HOSTS.items():
            if host in source:
                totals[site] += float(row.get("sessions") or 0)
                break
    return {f"ga4_referral_sessions_{site}": total for site, total in totals.items()}


async def _ga4_extras(
    client: ReportingClient, prop: str, start: date, end: date, calculator_event: str | None
) -> dict[str, float]:
    """Return visits (B16-3), key events per campaign (B16-3; these keys are DYNAMIC: one pair per campaign name, at most CAMPAIGN_ROWS a week, outside the Control panel key registry) and the weekly count of each named event (demo requests, leads, the calculator: A9-3) as site numbers."""
    out: dict[str, float] = {}
    visits = {
        str(r.get("newVsReturning") or "").lower(): float(r.get("sessions") or 0)
        for r in await client.ga4_report(prop, start, end, dimensions=["newVsReturning"], metrics=["sessions"])
    }
    returning, new = visits.get("returning", 0.0), visits.get("new", 0.0)
    out["ga4_sessions_returning"], out["ga4_sessions_new"] = returning, new
    out["ga4_return_visit_share"] = returning / (returning + new) * 100 if returning + new else 0.0
    campaigns = [
        r
        for r in await client.ga4_report(
            prop, start, end, dimensions=["sessionCampaignName"], metrics=["sessions", "keyEvents"]
        )
        if str(r.get("sessionCampaignName") or "").strip().lower() not in NO_CAMPAIGN
    ]
    seen: dict[str, str] = {}
    for r in sorted(campaigns, key=lambda r: -float(r.get("sessions") or 0))[:CAMPAIGN_ROWS]:
        name = str(r["sessionCampaignName"])
        slug = _slug(name)
        if (
            slug and seen.setdefault(slug, name) != name
        ):  # two campaigns that share their first 50 characters: the later one keeps its own key
            slug = f"{slug[:43]}_{hashlib.sha1(name.encode()).hexdigest()[:6]}"  # noqa: S324  a fingerprint, not a secret
        if slug:
            out[f"ga4_campaign_{slug}_sessions"] = float(r.get("sessions") or 0)
            out[f"ga4_campaign_{slug}_key_events"] = float(r.get("keyEvents") or 0)
    # The named events the team counts (book a demo, generate lead, the calculator): their own event counts for the week, whether or not GA4 marks them as key events (a mark
    # only counts from the day it was set, so 'keyEvents' above can read 0 for weeks before it). A name absent from the week reads 0, not no value. Add a name here: no other change.
    names = list(dict.fromkeys([*TRACKED_EVENTS, *([calculator_event] if calculator_event else [])]))
    flt = {"filter": {"fieldName": "eventName", "inListFilter": {"values": names}}}
    rows = await client.ga4_report(
        prop, start, end, dimensions=["eventName"], metrics=["eventCount"], dimension_filter=flt
    )
    counts: dict[str, float] = {}
    for r in rows:
        counts[str(r.get("eventName"))] = counts.get(str(r.get("eventName")), 0.0) + float(r.get("eventCount") or 0)
    for name in names:
        out[f"ga4_event_{_slug(name)}"] = counts.get(name, 0.0)
    if calculator_event:
        out["ga4_calculator_completions"] = counts.get(calculator_event, 0.0)
    out["reddit_referral_sessions"] = await _reddit_sessions(client, prop, start, end)  # the key community_watch.metrics reads
    out.update(await _listing_sessions(client, prop, start, end))  # A10-4: sessions from the review directories
    return out


# ---- one week -----------------------------------------------------------------------------------------------------------------------------------------


async def _write_pages(session: AsyncSession, entries: list[dict[str, Any]]) -> tuple[int, int]:
    """Per-page numbers by upsert. A row someone uploaded or typed (it has an upload or an author) is left alone."""
    if not entries:
        return 0, 0
    existing = {
        (r.asset_id, r.week_start, r.source, r.metric): r
        for r in await session.scalars(
            select(AssetMetric).where(
                AssetMetric.asset_id.in_({e["asset_id"] for e in entries}),
                AssetMetric.week_start.in_({e["week_start"] for e in entries}),
                AssetMetric.source.in_({e["source"] for e in entries}),
                AssetMetric.author_id.is_(None),
            )
        )  # fmt: skip
    }
    mine, skipped = [], 0
    for e in entries:
        row = existing.get((e["asset_id"], e["week_start"], e["source"], e["metric"]))
        if row is not None and (
            row.upload_id is not None or row.created_by_id is not None or (row.note or "") != SYNC_NOTE
        ):
            skipped += 1
        else:
            mine.append(e)
    return await upsert_many(session, mine, None), skipped


async def _write_site(
    session: AsyncSession, week: date, values: list[tuple[str, float, str | None, str]]
) -> tuple[int, int]:
    """Site totals into the metric values. This job's own row for the same key and day is replaced; a number someone else entered for it stays."""
    as_of, written, skipped = _as_of(week), 0, 0
    for key, value, unit, source in values:
        rows = (
            await session.scalars(
                select(MetricValueRecord).where(MetricValueRecord.metric_key == key, MetricValueRecord.as_of == as_of)
            )
        ).all()
        if any(not r.source.startswith("Google sync") for r in rows):
            skipped += 1
            continue
        if rows:
            rows[0].value, rows[0].unit, rows[0].source = Decimal(str(round(value, 4))), unit, source
        else:
            session.add(
                MetricValueRecord(
                    metric_key=key,
                    value=Decimal(str(round(value, 4))),
                    unit=unit,
                    as_of=as_of,
                    source=source,
                    note=SYNC_NOTE,
                )
            )
        written += 1
    await session.flush()
    return written, skipped


def to_site_rows(site_totals: dict[str, float]) -> list[tuple[str, float, str | None, str]]:
    """Site numbers as (key, value, unit, source text) rows for ``_write_site``."""
    units = {"search_console_ctr": "percent", "search_console_avg_position": "position", "ga4_return_visit_share": "percent"}
    return [(k, v, units.get(k, "count"), GA4_TEXT if k.startswith("ga4_") else SC_TEXT) for k, v in site_totals.items()]


async def sync_week(
    session: AsyncSession,
    client: ReportingClient,
    week: date,
    *,
    dry_run: bool,
    site: str,
    prop: str,
    calculator_event: str | None = None,
) -> GoogleSyncWeek:
    """Fetch one Mon-Sun week and write it. A dry run does exactly the same reading and matching, then undoes the writes."""
    start, end = week, _end(week)
    sc_pages = _fold_search(await client.search_analytics(site, start, end, dimensions=["page"]))
    sc_brandless = _fold_search(
        await client.search_analytics(site, start, end, dimensions=["page"], exclude_query_regex=BRAND_REGEX)
    )
    sc_all = await client.search_analytics(site, start, end, dimensions=[])
    sc_nonbrand = await client.search_analytics(site, start, end, dimensions=[], exclude_query_regex=BRAND_REGEX)
    ga_pages = _fold_ga4(
        await client.ga4_report(prop, start, end, dimensions=["landingPage"], metrics=["sessions", "keyEvents"])
    )
    ga_all = await client.ga4_report(prop, start, end, dimensions=[], metrics=["sessions", "keyEvents"])
    ga_views = _fold_views(
        await client.ga4_report(prop, start, end, dimensions=["pagePath"], metrics=["screenPageViews"])
    )
    extra = await _ga4_extras(client, prop, start, end, calculator_event)
    try:  # CF-3: the queries behind each page; a failure here is logged and never fails the page numbers
        queries = query_rows.fold(await client.search_analytics(site, start, end, dimensions=["page", "query"]))
    except Exception:  # noqa: BLE001
        logger.exception("Search Console query rows could not be read for the week of %s; the page numbers go on", start)
        queries = None

    addresses = await _address_map(session)
    pages = set(sc_pages) | set(sc_brandless) | set(ga_pages) | set(ga_views)
    entries: list[dict[str, Any]] = []
    unmatched: list[GoogleSyncUnmatched] = []
    matched = 0
    for key in sorted(pages):
        asset_id = addresses.get(key)
        if asset_id is None:
            unmatched.append(
                GoogleSyncUnmatched(
                    page=key,
                    clicks=sc_pages.get(key, {}).get("clicks", 0),
                    sessions=ga_pages.get(key, {}).get("sessions", 0),
                )
            )
            continue
        matched += 1
        numbers = [
            (SC_SOURCE, m, sc_pages[key][m]) for m in ("clicks", "impressions", "ctr", "position") if key in sc_pages
        ]
        # A page Google reported but with no non-brand queries that week had zero non-brand clicks: write the 0, so a tile can tell 'zero' from 'no data'.
        numbers += [
            (SC_SOURCE, f"nonbrand_{m}", sc_brandless.get(key, {}).get(m, 0.0))
            for m in ("clicks", "impressions")
            if key in sc_pages or key in sc_brandless
        ]
        numbers += [(GA4_SOURCE, m, ga_pages[key][m]) for m in ("sessions", "key_events") if key in ga_pages]
        numbers += [(GA4_SOURCE, "page_views", ga_views[key])] if key in ga_views else []
        entries += [
            {
                "asset_id": asset_id,
                "author_id": None,
                "week_start": week,
                "source": s,
                "metric": m,
                "value": Decimal(str(round(v, 4))),
                "note": SYNC_NOTE,
            }
            for s, m, v in numbers
        ]
    # An asset on the site that Google reported nothing for this week had no impressions: its numbers are 0, not missing (the Pillar pages tile reads these). Only for an asset that
    # EXISTED by that week's Sunday: a page registered later has no 0 for the weeks before it was there (a fake 0 would mislead). A real number Google did report is always written, above.
    silent = [aid for key, aid in addresses.items() if aid is not None and key not in pages and (key == SITE_HOST or key.startswith(SITE_HOST + "/"))]
    created = dict((await session.execute(select(AssetRecord.id, AssetRecord.created_at).where(AssetRecord.id.in_(silent)))).all()) if silent else {}
    for asset_id in silent:
        made = created.get(asset_id)
        if made is not None and made.date() > end:
            continue
        entries += [
            {"asset_id": asset_id, "author_id": None, "week_start": week, "source": SC_SOURCE, "metric": m, "value": Decimal(0), "note": SYNC_NOTE}
            for m in ("clicks", "impressions", "nonbrand_clicks", "nonbrand_impressions")
        ]
    unmatched.sort(key=lambda u: (-(u.clicks + u.sessions), u.page))

    site_totals = {
        "search_console_clicks": _total(sc_all, "clicks"), "search_console_nonbrand_clicks": _total(sc_nonbrand, "clicks"), "search_console_impressions": _total(sc_all, "impressions"),
        "search_console_ctr": _total(sc_all, "ctr") * 100, "search_console_avg_position": _total(sc_all, "position"), "ga4_sessions": _total(ga_all, "sessions"), "ga4_key_events": _total(ga_all, "keyEvents"),
    }  # fmt: skip
    site_totals |= extra
    site_rows = to_site_rows(site_totals)

    nested = await session.begin_nested()
    written_pages, skipped_pages = await _write_pages(session, entries)
    written_site, skipped_site = await _write_site(session, week, site_rows)
    if queries is not None:
        await query_rows.replace_week(session, week, queries)
    result = GoogleSyncWeek(
        week_start=start, week_end=end, dry_run=dry_run, pages_read=len(pages), pages_matched=matched, page_rows_written=written_pages, page_rows_skipped_manual=skipped_pages,
        site_rows_written=written_site, site_rows_skipped_manual=skipped_site, unmatched=unmatched[:UNMATCHED_SHOWN], site=site_totals,
    )  # fmt: skip
    if dry_run:
        await nested.rollback()
    else:
        await nested.commit()
    return result
