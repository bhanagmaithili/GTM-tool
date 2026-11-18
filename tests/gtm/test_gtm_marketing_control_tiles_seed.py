"""The tiles and "Counted by" loader: dry run first, nothing guessed, unknown keys refused, an admin's edits never overwritten, everything journaled."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from gtm.modules.marketing_plan import seed, seed_sources, seed_tiles
from gtm.modules.marketing_plan.models import LogRecord, SourceRecord, TileRecord, TrailRecord
from gtm.platform.errors import Unprocessable


async def _loaded(session):
    await seed.apply(session, dry_run=False)
    await seed_sources.apply(session, dry_run=False)


def _by_label(report):
    return {t["label"]: t for t in report["tiles"]}


async def test_the_dry_run_lists_every_tile_writes_nothing_and_holds_back_crm_record_tiles(db_session):
    await _loaded(db_session)
    report = await seed_tiles.apply(db_session, dry_run=True)
    assert report["dry_run"] is True and report["tile counts"] == {"to create": 34, "to create, no source yet": 5}
    tiles = _by_label(report)
    assert tiles["AI answers naming Beacon, 30 days"]["action"] == "create" and tiles["AI answers naming Beacon, 30 days"]["source_ref"] == "beacontrack_prompts_mentioned"
    assert tiles["Newsletter sends, last 60 days"]["kind"] == "manual" and tiles["Tier 1 accounts approved"]["action"] == "create" and tiles["London checklist done"]["action"] == "create, no source yet"
    assert len(report["overview tiles not loaded (no Overview motion to hold them)"]) == 4
    assert report["rule counts"] == {"rules to set": 9, "rules not mappable": 1, "rules that are records, not lead fields": 9}  # nothing guessed: the 19 rules from the Marketing agent
    assert (await db_session.scalar(select(func.count()).select_from(TileRecord))) == 0
    assert "_new" not in json.dumps(report)


async def test_apply_creates_the_readable_tiles_once_journals_them_and_leaves_edits_alone(db_session):
    await _loaded(db_session)
    first = await seed_tiles.apply(db_session, dry_run=False)
    assert first["tile counts"]["to create"] == 34 and first["tile counts"]["to create, no source yet"] == 5
    rows = (await db_session.scalars(select(TileRecord))).all()
    assert {(r.label, r.source_kind, r.source_ref) for r in rows} >= {("Non-brand search clicks, 28 days", "metric", "search_console_nonbrand_clicks"), ("Newsletter sends, last 60 days", "manual", None), ("London checklist done", "manual", None)}
    assert all(r.value is None for r in rows)  # no typed figure
    log = (await db_session.scalars(select(LogRecord).where(LogRecord.kind == "data_load"))).all()
    assert any("Results tiles loaded from the plan: 14 tiles" in e.text and e.by_user_id is None for e in log)
    assert (await db_session.scalar(select(func.count()).select_from(TrailRecord).where(TrailRecord.record_kind == "tile"))) == 39
    # An admin edits one; the next run says so and changes nothing.
    edited = next(r for r in rows if r.label == "Tracked AI prompts")
    edited.target = 12
    await db_session.commit()
    again = await seed_tiles.apply(db_session, dry_run=False)
    assert again["tile counts"].get("to create", 0) == 0 and again["tile counts"]["already there"] == 38 and again["tile counts"]["differs, left alone"] == 1
    await db_session.refresh(edited)
    assert edited.target == 12


async def test_an_unknown_metric_key_is_refused_and_an_apply_writes_nothing(db_session, tmp_path):
    await _loaded(db_session)
    bad = tmp_path / "tiles.json"
    bad.write_text(json.dumps({"tiles": [
        {"motion": "be-found", "label": "Good", "kind": "metric", "ref": "search_console_clicks", "target": 1, "window_days": 28, "context": None},
        {"motion": "be-found", "label": "Typo", "kind": "metric", "ref": "search_consle_clicks", "target": 1, "window_days": 28, "context": None}]}))
    report = await seed_tiles.apply(db_session, dry_run=True, tiles_file=bad)
    assert _by_label(report)["Typo"]["action"].startswith("refused: unknown metric key") and report["tile counts"]["refused"] == 1
    with pytest.raises(Unprocessable):
        await seed_tiles.apply(db_session, dry_run=False, tiles_file=bad)
    assert (await db_session.scalar(select(func.count()).select_from(TileRecord))) == 0


async def test_counted_by_rules_are_checked_against_real_lead_fields_and_never_overwrite_an_admins_mapping(db_session, tmp_path):
    await _loaded(db_session)
    sources = {s.source: s for s in (await db_session.scalars(select(SourceRecord))).all()}
    sources["Newsletter replies and clicks"].attribution_key = "utm_source=newsletter"
    await db_session.commit()
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"rules": {"LinkedIn lead forms on ads": "utm_source=LinkedIn", "Community answers": "nonsense=x", "Newsletter replies and clicks": "utm_source=brevo",
                                           "A source that is not there": "utm_source=x", "ROI calculator": None}}))
    report = await seed_tiles.apply(db_session, dry_run=True, rules_file=rules)
    actions = {r["source"]: r["action"] for r in report["rules"]}
    assert actions["LinkedIn lead forms on ads"] == "set" and actions["Community answers"].startswith("refused") and actions["Newsletter replies and clicks"] == "already mapped, left alone"
    assert actions["A source that is not there"].startswith("skipped") and actions["ROI calculator"] == "no rule: not mappable to one lead field"
    with pytest.raises(Unprocessable):
        await seed_tiles.apply(db_session, dry_run=False, rules_file=rules)  # one refused rule stops the whole apply
    rules.write_text(json.dumps({"rules": {"LinkedIn lead forms on ads": "utm_source=LinkedIn", "Newsletter replies and clicks": "utm_source=brevo"}}))
    await seed_tiles.apply(db_session, dry_run=False, rules_file=rules)
    await db_session.refresh(sources["LinkedIn lead forms on ads"])
    await db_session.refresh(sources["Newsletter replies and clicks"])
    assert sources["LinkedIn lead forms on ads"].attribution_key == "utm_source=linkedin"  # lower-cased as stored
    assert sources["Newsletter replies and clicks"].attribution_key == "utm_source=newsletter"
    assert any("counted by utm_source=linkedin (loaded from the plan)" in e.text for e in (await db_session.scalars(select(LogRecord))).all())


async def test_the_three_weekly_ga4_event_tiles_sit_on_be_found_bound_to_their_keys_over_seven_days(db_session):
    await _loaded(db_session)
    report = await seed_tiles.apply(db_session, dry_run=True)
    got = {t["source_ref"]: t for t in report["tiles"] if t["source_ref"] and t["source_ref"].startswith("ga4_event_")}
    assert set(got) == {"ga4_event_book_a_demo", "ga4_event_generate_lead", "ga4_event_roi_calculator_submit"} <= seed_tiles.METRIC_KEYS
    assert all(t["motion"] == "be-found" and t["kind"] == "metric" and t["window_days"] == 7 and t["target"] is None and t["action"] == "create" for t in got.values())
    assert got["ga4_event_book_a_demo"]["label"] == "Demo requests on the site (GA4, 7 days)"


async def test_the_three_review_directory_visit_tiles_read_the_sync_keys_over_seven_days_and_say_no_value_until_the_sync_is_on(db_session):
    await _loaded(db_session)
    report = await seed_tiles.apply(db_session, dry_run=True)
    keys = {f"ga4_referral_sessions_{k}" for k in ("g2", "capterra", "gartner")}
    got = {t["source_ref"]: t for t in report["tiles"] if t["source_ref"] in keys}
    assert set(got) == keys <= seed_tiles.METRIC_KEYS
    assert all(t["motion"] == "be-found" and t["kind"] == "metric" and t["window_days"] == 7 and t["target"] is None and t["action"] == "create" for t in got.values())
    assert got["ga4_referral_sessions_g2"]["label"] == "Visits from the G2 listing"
    plan = json.loads(seed_tiles.TILES_FILE.read_text())["tiles"]
    assert all("No value until the Google sync is on" in t["context"] for t in plan if t.get("ref") in keys)


async def test_the_review_site_tiles_read_what_the_review_numbers_page_stores_and_the_rank_is_typed(db_session):
    from gtm.modules.marketing_plan import review_numbers

    await _loaded(db_session)
    report = await seed_tiles.apply(db_session, dry_run=True)
    got = {t["label"]: t for t in report["tiles"]}
    reviews, rating, rank = got["Reviews on G2"], got["Rating on G2"], got["G2 category rank"]
    assert reviews["kind"] == "metric" and reviews["source_ref"] == review_numbers.key_of("g2", "count") and rating["source_ref"] == review_numbers.key_of("g2", "rating")
    assert {reviews["source_ref"], rating["source_ref"]} <= seed_tiles.METRIC_KEYS  # the keys the entry page writes
    assert rank["kind"] == "manual" and rank["source_ref"] is None  # no feed and no stored key: typed on the tile
    assert all(t["motion"] == "be-found" and t["action"] == "create" for t in (reviews, rating, rank))
