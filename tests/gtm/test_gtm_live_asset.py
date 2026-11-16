"""A3-3: a page going live gets its marketing asset and tracked link once, takes the asset that already has its address, and is found by the Search Console / GA4 sync by that address."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select

from gtm.modules.content import live_asset, publish_flow
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.google_sync.matcher import page_key
from gtm.modules.marketing_assets import metrics_service
from gtm.modules.marketing_assets.metrics_parse import normalise_url
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.notifications import service as notifications
from tests.gtm.test_gtm_content_publish_flow import _answer, _publishing, _zero

LIVE = "https://www.example.com/what-is-it"


async def _go_live(db_session, row, url=LIVE):
    await publish_flow.apply_result(db_session, row, _answer(row, "staged", staging_url="https://s.example.com/x"))
    assert await publish_flow.apply_result(db_session, row, _answer(row, "live", stage="status", live_url=url)) is True


async def _events(db_session, row, kind):
    return (await db_session.scalar(select(func.count()).select_from(PieceEvent).where(PieceEvent.piece_id == row.id, PieceEvent.kind == kind))) or 0


async def test_going_live_makes_the_asset_and_one_tracked_link_and_a_repeat_makes_nothing_more(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    monkeypatch.setattr(notifications, "emit", lambda *a, **k: _zero())
    await _go_live(db_session, row)
    asset = await db_session.get(AssetRecord, row.asset_id)
    assert asset.url == LIVE and asset.status == "posted"
    assert asset.utm_source and asset.utm_medium and asset.utm_campaign and asset.utm_content  # written once, so the link stays put
    assert await _events(db_session, row, "tracked_link") == 1
    link = await live_asset.after_posted(db_session, row)  # a second call (or a second live answer) adds nothing
    assert link and "utm_content=" in link and await _events(db_session, row, "tracked_link") == 1
    assert await publish_flow.apply_result(db_session, row, _answer(row, "live", stage="status", live_url=LIVE)) is False
    assert (await db_session.scalar(select(func.count()).select_from(AssetRecord))) == 1


async def test_an_asset_that_already_has_the_address_is_the_pages_asset_not_a_second_one(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    monkeypatch.setattr(notifications, "emit", lambda *a, **k: _zero())
    old = AssetRecord(id=uuid.uuid4(), asset_key="imported-what-is-it", title="What is it (imported)", kind="article", url="http://example.com/What-Is-It/")  # tidies to the same address
    db_session.add(old)
    await db_session.flush()
    await _go_live(db_session, row)
    assert row.asset_id == old.id and row.status == "posted"
    assert (await db_session.scalar(select(func.count()).select_from(AssetRecord))) == 1
    assert await _events(db_session, row, "asset_matched") == 1


async def test_two_assets_with_one_tidied_address_are_not_guessed_between(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    db_session.add_all([
        AssetRecord(id=uuid.uuid4(), asset_key="a-one", title="A", kind="article", url="https://example.com/what-is-it"),
        AssetRecord(id=uuid.uuid4(), asset_key="a-two", title="B", kind="article", url="https://www.example.com/what-is-it/"),
    ])  # fmt: skip
    await db_session.flush()
    asset, ambiguous = await live_asset.asset_at(db_session, LIVE)
    assert asset is None and ambiguous is True


async def test_the_weekly_google_sync_finds_the_page_by_its_address_once_it_is_live(api, db_session, monkeypatch):
    _, _, _, row = await _publishing(api, db_session, monkeypatch)
    monkeypatch.setattr(notifications, "emit", lambda *a, **k: _zero())
    await _go_live(db_session, row)
    found = await metrics_service._address_map(db_session)
    for raw in ("https://www.example.com/what-is-it?utm_source=x", "/what-is-it"):  # Search Console gives full addresses, GA4 gives paths
        assert found[page_key(raw, "example.com")] == row.asset_id
    assert normalise_url(LIVE) in found
