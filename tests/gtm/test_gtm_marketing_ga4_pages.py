"""A2-3: GA4 sessions per channel, the way Channel 1 reads Search Console clicks: a tile scoped to a channel sums its registered pages for the latest synced GA4 week as of that Sunday, the page table
shows each page's sessions beside its clicks, and no pages or no GA4 week yet is a reason, never a zero. Search Console readings stay as they were."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_plan import page_numbers, page_scope, tile_values
from tests.gtm.test_gtm_marketing_pillar_pages import BEFORE, LAST, _metric, _page, _tile

COMPARISON = "Comparison pages"


def _ga4(session, asset, week, metric, value):
    session.add(AssetMetric(id=uuid.uuid4(), asset_id=asset.id, week_start=week, source="ga4", metric=metric, value=Decimal(str(value))))


async def test_a_scoped_ga4_tile_sums_the_channels_pages_for_the_latest_ga4_week_as_of_its_sunday(db_session):
    one, two = await _page(db_session, "c1", "https://beacon.li/vs-a", channel=COMPARISON), await _page(db_session, "c2", "https://beacon.li/vs-b", channel=COMPARISON)
    other = await _page(db_session, "b1", "https://beacon.li/blog/x", channel="Blog articles")
    for asset, before, last in ((one, 10, 12), (two, 3, 8), (other, 500, 900)):
        _ga4(db_session, asset, BEFORE, "sessions", before)
        _ga4(db_session, asset, LAST, "sessions", last)
    _ga4(db_session, one, LAST, "key_events", 2)
    _metric(db_session, one, LAST, "clicks", 77)  # Search Console under the same asset must not leak into the GA4 sum
    await db_session.commit()
    value, source, as_of = await tile_values._asset_metric(db_session, _tile(f"ga4_sessions@channel:{COMPARISON}"))
    assert value == 20 and as_of == datetime(2026, 11, 15) and source.startswith("GA4, sessions, week of 9 to 15 Nov") and "2 pages" in source
    assert (await tile_values._asset_metric(db_session, _tile(f"ga4_key_events@channel:{COMPARISON}")))[0] == 2
    assert (await tile_values._asset_metric(db_session, _tile("ga4_sessions@asset:c2")))[0] == 8
    assert (await tile_values._asset_metric(db_session, _tile(f"clicks@channel:{COMPARISON}")))[0] == 77  # a Search Console key reads exactly as before


async def test_no_pages_or_no_ga4_week_is_a_reason_and_never_a_zero(db_session):
    assert await tile_values._asset_metric(db_session, _tile(f"ga4_sessions@channel:{COMPARISON}")) == (None, page_scope.GA4_REASON, None)  # nothing registered
    page = await _page(db_session, "c1", "https://beacon.li/vs-a", channel=COMPARISON)
    _metric(db_session, page, LAST, "clicks", 5)  # Search Console only: still no GA4 numbers
    await db_session.commit()
    assert await tile_values._asset_metric(db_session, _tile(f"ga4_sessions@channel:{COMPARISON}")) == (None, page_scope.GA4_REASON, None)
    assert "No GA4 numbers for these pages yet: register the pages as assets (Marketing > Assets)" in page_scope.GA4_REASON


async def test_the_page_table_adds_ga4_beside_the_clicks_and_renames_nothing(db_session):
    a, b, c = [await _page(db_session, k, f"https://beacon.li/{k}", channel=COMPARISON) for k in ("a", "b", "c")]
    _metric(db_session, a, LAST, "nonbrand_clicks", 3)
    _ga4(db_session, a, LAST, "sessions", 40)
    _ga4(db_session, a, LAST, "key_events", 1)
    _ga4(db_session, b, LAST, "sessions", 0)  # a real zero
    await db_session.commit()
    view = await page_numbers.for_channel(db_session, COMPARISON)
    rows = {p.title: p for p in view.pages}
    assert (rows["a"].ga4_sessions, rows["a"].ga4_key_events, rows["a"].nonbrand_clicks) == (40.0, 1.0, 3.0)
    assert (rows["b"].ga4_sessions, rows["c"].ga4_sessions) == (0.0, None)
    assert view.ga4_week_start == LAST and view.total_ga4_sessions == 40 and view.ga4_reason is None and view.total_nonbrand_clicks == 3 and view.week_start == LAST


async def test_a_channel_with_no_pages_or_no_ga4_says_why(db_session):
    empty = await page_numbers.for_channel(db_session, "Podcast")
    assert empty.pages == [] and empty.ga4_reason == page_scope.GA4_REASON and empty.total_ga4_sessions is None
    page = await _page(db_session, "a", "https://beacon.li/a", channel=COMPARISON)
    _metric(db_session, page, LAST, "nonbrand_clicks", 3)
    await db_session.commit()
    view = await page_numbers.for_channel(db_session, COMPARISON)
    assert view.week_start == LAST and view.ga4_week_start is None and view.total_ga4_sessions is None and view.ga4_reason == page_scope.GA4_REASON and view.pages[0].ga4_sessions is None
