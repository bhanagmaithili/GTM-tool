"""Search rows for the X-8 idea slot: our own pages' Search Console numbers, the last weeks against the weeks before (the Google sync already wrote them into asset_metrics). An empty store is
an empty list, never an error and never invented rows."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from gtm.modules.google_sync import search_rows
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord

TODAY = date(2026, 11, 18)  # a Wednesday: the last finished week starts Mon 9 Nov
LAST = date(2026, 11, 9)
RECENT = [LAST - timedelta(weeks=i) for i in range(4)]  # Oct 19 .. Nov 9
EARLIER = [LAST - timedelta(weeks=i) for i in range(4, 8)]  # Sep 21 .. Oct 12


async def _page(db, n: int, *, url: str | None = None, title: str | None = None) -> uuid.UUID:
    asset = AssetRecord(id=uuid.uuid4(), asset_key=f"a-{n}-{uuid.uuid4().hex[:6]}", title=title or f"Page {n}", kind="article", url=url if url is not None else f"https://beacon.li/page-{n}")
    db.add(asset)
    await db.flush()
    return asset.id


async def _week(db, asset_id, week: date, *, clicks: float, impressions: float, position: float = 10.0, source: str = "search_console") -> None:
    for metric, value in (("clicks", clicks), ("impressions", impressions), ("ctr", clicks / impressions if impressions else 0), ("position", position)):
        db.add(AssetMetric(id=uuid.uuid4(), asset_id=asset_id, week_start=week, source=source, metric=metric, value=value))
    await db.flush()


async def test_the_last_weeks_against_the_weeks_before_ranked_by_the_change_in_clicks(db_session):
    big, small, flat = await _page(db_session, 1), await _page(db_session, 2), await _page(db_session, 3)
    for week in RECENT:
        await _week(db_session, big, week, clicks=50, impressions=1000, position=6.0)  # 200 clicks, 4000 impressions
        await _week(db_session, small, week, clicks=2, impressions=100)  # 8 / 400
        await _week(db_session, flat, week, clicks=10, impressions=500)  # 40 / 2000
    for week in EARLIER:
        await _week(db_session, big, week, clicks=25, impressions=900)  # 100 clicks before: +100
        await _week(db_session, small, week, clicks=2, impressions=100)  # 8: no change
        await _week(db_session, flat, week, clicks=7.5, impressions=500)  # 30: +10
    await db_session.commit()

    rows = await search_rows.search_rows(db_session, 4, today=TODAY)

    assert [r["url"] for r in rows] == ["https://beacon.li/page-1", "https://beacon.li/page-3", "https://beacon.li/page-2"]  # +100, +10, 0
    top = rows[0]
    assert (top["clicks"], top["impressions"], top["clicks_prev"], top["impressions_prev"], top["change_pct"]) == (200, 4000, 100, 3600, 100.0)
    assert top["ctr"] == 0.05 and top["position"] == 6.0 and top["title"] == "Page 1"
    assert rows[2]["change_pct"] == 0.0


async def test_a_page_with_no_clicks_before_has_no_percent_and_is_still_listed(db_session):
    new = await _page(db_session, 1)
    for week in RECENT:
        await _week(db_session, new, week, clicks=3, impressions=200)
    await db_session.commit()
    [row] = await search_rows.search_rows(db_session, 4, today=TODAY)
    assert row["clicks_prev"] == 0 and row["change_pct"] is None and row["clicks"] == 12


async def test_only_pages_with_an_address_and_search_console_numbers_count_and_the_list_is_capped_at_forty(db_session):
    no_url = await _page(db_session, 0, url="")
    asset = await db_session.get(AssetRecord, no_url)
    asset.url = None  # an asset with no page address is not a page of ours the sync could match
    other_source = await _page(db_session, 1)
    for week in RECENT:
        await _week(db_session, no_url, week, clicks=9, impressions=900)
        await _week(db_session, other_source, week, clicks=9, impressions=900, source="ga4")
    for n in range(50):
        page = await _page(db_session, 100 + n)
        await _week(db_session, page, LAST, clicks=n + 1, impressions=100)
    await db_session.commit()

    rows = await search_rows.search_rows(db_session, 4, today=TODAY)

    assert len(rows) == 40 and rows[0]["clicks"] == 50  # biggest change first
    assert all(r["url"].startswith("https://beacon.li/page-1") for r in rows)  # none of the no-address or ga4-only assets


async def test_nothing_in_the_store_is_an_empty_list_and_no_search_data_not_an_error(db_session):
    assert await search_rows.search_rows(db_session, 4, today=TODAY) == []
    assert await search_rows.has_search_data(db_session) is False
    page = await _page(db_session, 1)
    await db_session.commit()
    assert await search_rows.search_rows(db_session, 4, today=TODAY) == []  # an asset with no numbers yet
    assert await search_rows.has_search_data(db_session) is False
    await _week(db_session, page, LAST, clicks=1, impressions=10)
    await db_session.commit()
    assert await search_rows.has_search_data(db_session) is True


async def test_rows_carry_only_counts_titles_and_addresses_of_our_pages(db_session):
    page = await _page(db_session, 1)
    await _week(db_session, page, LAST, clicks=1, impressions=10)
    await db_session.commit()
    [row] = await search_rows.search_rows(db_session, 4, today=TODAY)
    assert set(row) == {"url", "title", "clicks", "impressions", "ctr", "position", "clicks_prev", "impressions_prev", "change_pct"}
