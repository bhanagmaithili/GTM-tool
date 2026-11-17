"""X-3 and E46-1: every seeded tile is bound to something that exists or is deliberately 'No source yet'; the loader binds an event tile to the ONE event it names, and binds an untouched 'No source yet' tile, never an edited one."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.events.models import EventRecord
from gtm.modules.marketing_plan import crm_readers, seed, seed_sources, seed_tiles
from gtm.modules.marketing_plan.models import TileRecord, TrailRecord
from gtm.platform.types import utc_now_naive

EVENT_TILES = {"event_checklist", "event_accounts", "event_meetings", "event_spend", "event_champions"}
NO_READER_YET = {"referrals_by_listing"}  # seeded with no reader: shows 'No source yet' (never zero) until one is written


async def _loaded(session):
    await seed.apply(session, dry_run=False)
    await seed_sources.apply(session, dry_run=False)


def _event(name, workspace="sales"):
    today = utc_now_naive().date()
    return EventRecord(name=name, date_start=today - timedelta(days=1), date_end=today, workspace=workspace)


def test_every_seeded_tile_reads_something_that_exists_or_is_named_as_waiting():
    for t in json.loads(seed_tiles.TILES_FILE.read_text())["tiles"]:
        ref = t.get("ref") or ""
        if t["kind"] == "metric":
            assert ref in seed_tiles.METRIC_KEYS, t["label"]
        elif t["kind"] == "crm_record" and ":@" not in ref:
            assert crm_readers.valid(ref) or ref in NO_READER_YET, f"{t['label']}: {ref} has no reader and is not listed as waiting"
        elif t["kind"] == "crm_record":
            assert ref.partition(":@")[0] in EVENT_TILES | {"leads_by_source", "ads_cost_per_lead"}, t["label"]


async def test_an_event_tile_is_bound_to_the_one_event_its_name_matches_else_left_without_a_source(db_session):
    await _loaded(db_session)
    report = await seed_tiles.apply(db_session, dry_run=True)
    by_label = {t["label"]: t for t in report["tiles"]}
    assert by_label["London checklist done"]["action"] == "create, no source yet" and "0 events" in by_label["London checklist done"]["event match"]
    london = _event("CCO Summit London")
    db_session.add_all([london, _event("CCO Summit London (partner copy)", workspace="partner")])  # a Partnerships event never counts
    await db_session.commit()
    report = await seed_tiles.apply(db_session, dry_run=True)
    line = {t["label"]: t for t in report["tiles"]}["London checklist done"]
    assert line["action"] == "create" and line["source_ref"] == f"event_checklist:{london.id}" and "1 events" in line["event match"]
    db_session.add(_event("CCO Summit London 2027"))
    await db_session.commit()
    line = {t["label"]: t for t in (await seed_tiles.apply(db_session, dry_run=True))["tiles"]}["London checklist done"]
    assert line["action"] == "create, no source yet" and "2 events" in line["event match"] and "pick the event" in line["event match"]


async def test_an_untouched_no_source_tile_is_bound_later_and_an_edited_one_is_left_alone(db_session):
    await _loaded(db_session)
    await seed_tiles.apply(db_session, dry_run=False)  # no event yet: the five event tiles are made as 'No source yet'
    tiles = {t.label: t for t in (await db_session.scalars(select(TileRecord))).all()}
    assert tiles["London checklist done"].source_kind == "manual" and tiles["Champions attending"].source_kind == "manual"
    london = _event("CCO Summit London")
    db_session.add(london)
    tiles["Meetings booked"].value = 4  # someone typed a figure into this one
    await db_session.commit()
    dry = await seed_tiles.apply(db_session, dry_run=True)
    actions = {t["label"]: t["action"] for t in dry["tiles"]}
    assert actions["London checklist done"].startswith("bind") and actions["Meetings booked"] == "differs, left alone"
    assert dry["tile counts"]["to bind"] == 4 and (await db_session.scalar(select(TileRecord.source_ref).where(TileRecord.label == "London checklist done"))) is None  # a dry run changes nothing
    await seed_tiles.apply(db_session, dry_run=False)
    await db_session.refresh(tiles["London checklist done"])
    await db_session.refresh(tiles["Meetings booked"])
    assert (tiles["London checklist done"].source_kind, tiles["London checklist done"].source_ref) == ("crm_record", f"event_checklist:{london.id}")
    assert "No source yet" not in (tiles["London checklist done"].context or "")
    assert tiles["Meetings booked"].source_kind == "manual" and tiles["Meetings booked"].source_ref is None and tiles["Meetings booked"].value == 4
    trail = (await db_session.scalars(select(TrailRecord).where(TrailRecord.record_id == tiles["London checklist done"].id, TrailRecord.action == "update"))).all()
    assert {t.field for t in trail} == {"source_kind", "source_ref", "context"}
    again = await seed_tiles.apply(db_session, dry_run=False)
    assert again["tile counts"].get("to bind", 0) == 0
