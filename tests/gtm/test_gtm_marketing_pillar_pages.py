"""Channel 1, Pillar pages, part (c): non-brand Search Console clicks PER PAGE into the Control panel. A tile scoped to a channel reads the latest synced week as of its Sunday, the page table
lists each page, a page Google did not report is a real 0, an empty scope says why (never zero), and Mark as posted attaches to a page that is already registered."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content.posting import apply_posted
from gtm.modules.google_sync import service
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan import page_numbers, page_scope, tile_values
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TileRecord
from gtm.platform.errors import Conflict
from tests.gtm.test_gtm_google_sync import WEEK, Fake
from tests.gtm.test_gtm_marketing_control import _person, _plan

PILLAR = "Pillar pages (5)"
LAST, BEFORE = date(2026, 11, 9), date(2026, 11, 2)


async def _page(session, key, url, channel=PILLAR, title=None, created=datetime(2026, 1, 1, tzinfo=UTC)):
    asset = AssetRecord(
        id=uuid.uuid4(),
        asset_key=key,
        title=title or key,
        kind="page",
        channel=channel,
        program="be-found",
        url=url,
        created_at=created,
    )
    session.add(asset)
    await session.flush()
    return asset


def _metric(session, asset, week, metric, value):
    session.add(
        AssetMetric(
            id=uuid.uuid4(),
            asset_id=asset.id,
            week_start=week,
            source="search_console",
            metric=metric,
            value=Decimal(str(value)),
        )
    )


def _tile(ref, window=7, motion_id=None):
    return TileRecord(
        motion_id=motion_id or uuid.uuid4(),
        label="Pillar pages: non-brand clicks",
        source_kind="asset_metric",
        source_ref=ref,
        window_days=window,
        sort_order=1,
    )


async def test_the_scoped_tile_sums_the_channels_pages_for_the_latest_synced_week_as_of_its_sunday(db_session):
    one, two = (
        await _page(db_session, "p1", "https://beacon.li/p1"),
        await _page(db_session, "p2", "https://beacon.li/p2"),
    )
    other = await _page(db_session, "blog", "https://beacon.li/blog/x", channel="Blog articles")
    for asset, before, last in ((one, 4, 5), (two, 2, 1), (other, 90, 100)):
        _metric(db_session, asset, BEFORE, "nonbrand_clicks", before)
        _metric(db_session, asset, LAST, "nonbrand_clicks", last)
    await db_session.commit()
    value, source, as_of = await tile_values._asset_metric(
        db_session, _tile("nonbrand_clicks@channel:Pillar pages", window=7)
    )
    # a 7-day window from a Tuesday would have missed Monday 9 Nov: the scoped tile takes the latest synced week, so it does not
    assert value == 6 and as_of == datetime(2026, 11, 15) and "9 to 15 Nov" in source and "2 pages" in source
    # the channel matches by name without a trailing count, either way round
    assert (await tile_values._asset_metric(db_session, _tile("nonbrand_clicks@channel:Pillar pages (6)")))[0] == 6
    assert (await tile_values._asset_metric(db_session, _tile("nonbrand_clicks@asset:p1")))[0] == 5  # one page
    plain = await tile_values._asset_metric(
        db_session, _tile("nonbrand_clicks", window=3650)
    )  # no scope: the old rule over every asset, untouched
    assert plain[0] == 4 + 5 + 2 + 1 + 90 + 100


async def test_nothing_to_show_says_why_and_is_never_zero(db_session):
    none_yet = await tile_values._asset_metric(db_session, _tile("nonbrand_clicks@channel:Pillar pages"))
    assert none_yet == (None, page_scope.REASON, None)  # no page registered
    await _page(db_session, "p1", "https://beacon.li/p1")
    await db_session.commit()
    assert await tile_values._asset_metric(db_session, _tile("nonbrand_clicks@channel:Pillar pages")) == (
        None,
        page_scope.REASON,
        None,
    )  # registered, no sync yet
    ceo, _ = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    motion = (await db_session.scalars(select(MotionRecord).limit(1))).first()
    tile = _tile("nonbrand_clicks@channel:Pillar pages", motion_id=motion.id)
    db_session.add(tile)
    await db_session.flush()
    await tile_values.apply(db_session, [tile])
    assert (
        tile.value is None and "No Search Console numbers" in tile.value_source
    )  # what the page shows: the reason, not a zero


async def test_the_page_table_lists_each_page_a_missing_week_is_null_and_a_zero_is_a_zero(db_session):
    a, b, c = (
        await _page(db_session, "a", "https://beacon.li/a"),
        await _page(db_session, "b", "https://beacon.li/b"),
        await _page(db_session, "c", "https://beacon.li/c"),
    )
    _metric(db_session, a, LAST, "nonbrand_clicks", 3)
    _metric(db_session, a, LAST, "position", 8.5)
    _metric(db_session, b, LAST, "nonbrand_clicks", 0)  # a real zero
    await db_session.commit()
    view = await page_numbers.for_channel(db_session, PILLAR)
    assert (
        view.week_start == LAST
        and view.as_of == date(2026, 11, 15)
        and view.total_nonbrand_clicks == 3
        and view.reason is None
    )
    assert [(p.title, p.nonbrand_clicks) for p in view.pages] == [("a", 3.0), ("b", 0.0), ("c", None)] and view.pages[
        0
    ].position == 8.5  # sorted by clicks; c has no number
    empty = await page_numbers.for_channel(db_session, "Podcast")
    assert empty.pages == [] and empty.reason == page_scope.REASON and empty.total_nonbrand_clicks is None


async def test_a_page_google_did_not_report_gets_a_real_zero_from_the_sync(api, db_session):
    seen = await _page(
        db_session, "np", "https://beacon.li/no-asset"
    )  # Google reports it, but with no non-brand queries
    quiet = await _page(db_session, "quiet", "https://beacon.li/quiet-page")  # Google reports nothing at all for it
    linkedin = await _page(db_session, "li", "https://www.linkedin.com/posts/x")  # not on the site: left alone
    await db_session.commit()
    await service.sync_week(db_session, Fake(), WEEK, dry_run=False)
    rows = {
        (r.asset_id, r.metric): float(r.value)
        for r in (await db_session.scalars(select(AssetMetric).where(AssetMetric.week_start == WEEK))).all()
    }
    assert (
        rows[(seen.id, "nonbrand_clicks")] == 0 and rows[(seen.id, "clicks")] == 5
    )  # clicks are real, the non-brand part is 0
    assert (
        rows[(quiet.id, "nonbrand_clicks")] == 0
        and rows[(quiet.id, "clicks")] == 0
        and rows[(quiet.id, "nonbrand_impressions")] == 0
    )
    assert not any(asset_id == linkedin.id for asset_id, _ in rows)
    view = await page_numbers.for_channel(db_session, "Pillar pages")
    assert view.total_nonbrand_clicks == 0 and {
        p.title: p.nonbrand_clicks for p in view.pages if p.title in ("np", "quiet")
    } == {"np": 0.0, "quiet": 0.0}


async def test_the_channel_pages_endpoint_is_for_marketing_admins_and_reads_the_channel_by_name(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    _, rep = await _person(db_session, "ae")
    channel = (await db_session.scalars(select(ChannelRecord).limit(1))).first()
    page = await _page(db_session, "e1", "https://beacon.li/e1", channel=f"{channel.name} (9)")
    _metric(db_session, page, LAST, "nonbrand_clicks", 7)
    await db_session.commit()
    url = f"/api/v2/marketing/control/channels/{channel.id}/pages"
    assert (await api.get(url, headers=rep)).status_code == 403
    out = (await api.get(url, headers=h)).json()
    assert out["as_of"] == "2026-11-15" and out["total_nonbrand_clicks"] == 7 and out["pages"][0]["title"] == "e1"
    assert (await api.get(f"/api/v2/marketing/control/channels/{uuid.uuid4()}/pages", headers=h)).status_code == 404


async def test_mark_as_posted_attaches_to_a_page_that_is_already_registered_and_never_makes_a_second(db_session):
    existing = await _page(db_session, "pillar-1", "https://beacon.li/pillar/one", channel=None)
    piece = ContentPieceRecord(
        id=uuid.uuid4(), kind="page", title="Pillar one", channel=PILLAR, program="be-found", status="approved"
    )
    db_session.add(piece)
    await db_session.flush()
    await apply_posted(
        db_session, None, piece, "https://www.beacon.li/pillar/one/?utm=x"
    )  # the same page, spelled differently
    await db_session.commit()
    assert piece.asset_id == existing.id and piece.status == "posted"
    assets = (await db_session.scalars(select(AssetRecord))).all()
    assert (
        len(assets) == 1
        and assets[0].url == "https://beacon.li/pillar/one"
        and assets[0].channel == PILLAR
        and assets[0].status == "posted"
    )  # attached, address kept, channel filled
    brand_new = ContentPieceRecord(
        id=uuid.uuid4(), kind="page", title="Pillar two", channel=PILLAR, program="be-found", status="approved"
    )
    db_session.add(brand_new)
    await db_session.flush()
    await apply_posted(db_session, None, brand_new, "https://beacon.li/pillar/two")
    assert len((await db_session.scalars(select(AssetRecord))).all()) == 2  # a new address still makes its asset
    second = ContentPieceRecord(
        id=uuid.uuid4(), kind="page", title="Pillar one again", channel=PILLAR, program="be-found", status="approved"
    )
    db_session.add(second)
    await db_session.flush()
    with pytest.raises(
        Conflict
    ):  # a second PIECE at an address another piece already posted at is still refused, as before
        await apply_posted(db_session, None, second, "https://beacon.li/pillar/one")


async def test_no_fake_zero_for_a_week_before_the_page_was_registered(api, db_session):
    """The explicit 0 is only for an asset that existed by the week's Sunday (15 Nov): a page registered later has no number for that week, not a zero."""
    old = await _page(db_session, "old", "https://beacon.li/old-page")  # registered in January
    inside = await _page(
        db_session, "inside", "https://beacon.li/inside-page", created=datetime(2026, 11, 10, tzinfo=UTC)
    )  # registered during the week
    later = await _page(
        db_session, "later", "https://beacon.li/later-page", created=datetime(2026, 11, 16, tzinfo=UTC)
    )  # the day after the week ended
    await db_session.commit()
    await service.sync_week(db_session, Fake(), WEEK, dry_run=False)
    have = {
        r.asset_id for r in (await db_session.scalars(select(AssetMetric).where(AssetMetric.week_start == WEEK))).all()
    }
    assert old.id in have and inside.id in have  # existed by Sunday: a real 0
    assert later.id not in have  # did not exist yet: nothing written, no fake zero
    view = await page_numbers.for_channel(db_session, "Pillar pages")
    assert {p.title: p.nonbrand_clicks for p in view.pages} == {"old": 0.0, "inside": 0.0, "later": None}
