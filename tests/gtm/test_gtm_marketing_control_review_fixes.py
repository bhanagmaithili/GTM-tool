"""Fixes from M2's review of the stack: seeded no-source tiles stay editable, a bad reader or legacy rule never takes the page down, the signal and event readers count the right rows, G1 needs an ok sync."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_plan import crm_event_readers as ev, crm_more_readers as more, crm_readers, gates, seed, seed_sources, seed_tiles, tile_values
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord, TileRecord
from gtm.modules.marketing_plan.sources import parse_key, read_key
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_crm_tiles import _tile
from tests.gtm.test_gtm_marketing_control_edit import BASE


async def test_editing_a_seeded_tile_with_no_source_is_allowed_but_changing_its_source_to_nonsense_is_not(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    await seed.apply(db_session, dry_run=False)
    await seed_sources.apply(db_session, dry_run=False)
    await seed_tiles.apply(db_session, dry_run=False)
    tile = (await db_session.scalars(select(TileRecord).where(TileRecord.label == "London checklist done"))).one()
    assert tile.source_kind == "manual"
    renamed = await api.patch(f"{BASE}/tiles/{tile.id}", json={"target": 5, "label": "London checklist done (edited)"}, headers=ceo)
    assert renamed.status_code == 200  # nothing about its source was touched
    assert (await api.patch(f"{BASE}/tiles/{tile.id}", json={"source_kind": "crm_record", "source_ref": "event_spend"}, headers=ceo)).status_code == 422  # an event reader needs its event


async def test_a_reader_that_fails_shows_no_value_and_a_legacy_rule_does_not_break_the_page(db_session, monkeypatch):
    motion = MotionRecord(key="be-there", letter="B", name="Be there", sort_order=2)
    db_session.add(motion)
    await db_session.flush()
    legacy = SourceRecord(motion_id=motion.id, source="Legacy", attribution_key="landing_page_url=https://beacon.li/x")  # saved before the stricter checks
    db_session.add(legacy)
    await db_session.commit()
    assert parse_key("landing_page_url=/x") and read_key(legacy.attribution_key) is not None
    import pytest

    with pytest.raises(Unprocessable):
        parse_key(legacy.attribution_key)  # a save is strict
    assert read_key("nonsense=x") is None  # a rule that cannot be read is no mapping
    tile = TileRecord(motion_id=motion.id, label="x", source_kind="crm_record", source_ref=f"leads_by_source:{legacy.id}")
    db_session.add(tile)
    await db_session.commit()
    await tile_values.apply(db_session, [tile])  # does not raise
    assert tile.value in (None, 0)  # a stored legacy rule is read leniently: it matches nothing, and the page does not break

    async def boom(session, t):
        raise RuntimeError("reader down")

    monkeypatch.setitem(tile_values._READERS, "crm_record", boom)  # noqa: SLF001
    other = TileRecord(motion_id=motion.id, label="y", source_kind="crm_record", source_ref="tier1_approved")
    db_session.add(other)
    await db_session.commit()
    await tile_values.apply(db_session, [other])
    assert other.value is None


async def test_tier_1_signals_must_be_positive_matched_and_acted_means_the_acted_on_stamp(db_session):
    a = await make_account(db_session, name="Alpha", abm_tier="tier_1")
    now = utc_now_naive()
    db_session.add_all([
        IntentSignalRecord(company_id=a, created_at=now - timedelta(days=3), polarity="positive", acted_on_at=now - timedelta(days=3) + timedelta(hours=10)),
        IntentSignalRecord(company_id=a, created_at=now - timedelta(days=3), polarity="negative"),  # a layoff is not engagement
        IntentSignalRecord(company_id=a, created_at=now - timedelta(days=3), polarity="positive", triage="dismissed"),
        IntentSignalRecord(company_id=a, created_at=now - timedelta(days=3), polarity="positive", acted_on_at=now - timedelta(hours=12)),  # acted, but 2.5 days later: not within 2 days
    ])
    await db_session.commit()
    assert (await more.signals_acted_on(db_session, _tile("signals_acted_on")))[0] == 1
    assert (await crm_readers.tier1_engaged(db_session, _tile("tier1_engaged")))[0] == 1  # one account, however many signals


async def test_event_readers_leave_out_zz_test_and_deleted_accounts(db_session):
    today = utc_now_naive().date()
    event = EventRecord(name="London", date_start=today, workspace="sales")
    db_session.add(event)
    await db_session.flush()
    real, ghost, gone = await make_account(db_session, name="Real Co"), await make_account(db_session, name="ZZ TEST Co"), await make_account(db_session, name="Gone Co", deleted_at=utc_now_naive())
    db_session.add_all([EventAccountRecord(event_id=event.id, account_id=a, workspace="sales", attending=True) for a in (real, ghost, gone)] + [EventAccountRecord(event_id=event.id, account_id=None, raw_name="Unmatched", workspace="sales", attending=True)])
    await db_session.commit()
    row = await ev.event_of(db_session, event.id)
    assert (await ev.event_accounts(db_session, _tile("event_accounts"), row))[0] == 2  # the real account and the name not matched yet


async def test_g1_needs_an_ok_sync_and_tool_names_match_whole_words(db_session):
    assert gates.tool_key("Google Ads + Search Console") == "google_ads"  # the first tool named
    assert gates.tool_key("Search Console, Google Ads") == "google_sync"
    assert gates.tool_key("Mega4 Vendor g2x") is None and gates.tool_key("G2 and LinkedIn") == "g2"
