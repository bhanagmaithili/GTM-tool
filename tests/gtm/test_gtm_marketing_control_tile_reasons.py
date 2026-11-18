"""An empty computed tile says why in plain words (never a bare 'No value yet'), and a tile that has a value keeps its real source."""
from __future__ import annotations

from datetime import datetime

from gtm.modules.marketing_plan import tile_values
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import MotionRecord, TileRecord


async def _tiles(db_session, *specs):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    db_session.add(motion)
    await db_session.flush()
    tiles = [TileRecord(motion_id=motion.id, label=ref or kind, source_kind=kind, source_ref=ref, window_days=30) for kind, ref in specs]
    db_session.add_all(tiles)
    await db_session.commit()
    return tiles


async def test_an_empty_tile_says_why_by_where_its_number_comes_from(db_session):
    google, review, beacon, ads, crm = await _tiles(db_session, ("metric", "search_console_clicks"), ("metric", "review_g2_count"), ("metric", "beacontrack_prompts_tracked"), ("ads_spend", "linkedin"), ("crm_record", "tier1_pipeline"))
    await tile_values.apply(db_session, [google, review, beacon, ads, crm])
    assert all(t.value is None for t in (google, review, beacon, ads, crm))
    assert "Google sync" in google.value_source and google.value_source.startswith("No data yet")
    assert "review-site numbers page" in review.value_source
    assert "CSV import" in beacon.value_source
    assert "ads export" in ads.value_source
    assert "never shown as zero" in crm.value_source


async def test_a_tile_with_a_value_keeps_its_source_and_a_broken_reader_says_so(db_session, monkeypatch):
    has, broken = await _tiles(db_session, ("metric", "search_console_clicks"), ("crm_record", "tier1_approved"))
    db_session.add(MetricValueRecord(metric_key="search_console_clicks", value=12, source="google_sync", as_of=datetime(2026, 11, 15)))
    await db_session.commit()

    async def boom(session, t):
        raise RuntimeError("reader down")

    monkeypatch.setitem(tile_values._READERS, "crm_record", boom)  # noqa: SLF001
    await tile_values.apply(db_session, [has, broken])
    assert has.value == 12 and has.value_source == "google_sync"
    assert broken.value is None and "could not be read" in broken.value_source
