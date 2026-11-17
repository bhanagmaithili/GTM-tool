"""The CRM record tile kind (part a): Tier 1, meetings, pipeline, approved facts, permissions, expansion. Read-only, no ZZ TEST or deleted accounts, no zero for what cannot be worked out."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import text

from gtm.modules.advocacy.models import ClientPermissionRecord
from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.expansion.models import ExpansionMilestoneRecord, ExpansionPlayRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_plan import crm_readers, seed, seed_sources, tile_values
from gtm.modules.marketing_plan.models import MotionRecord, TileRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_deal, make_prospect
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


def _tile(ref, window=30):
    return TileRecord(motion_id=uuid.uuid4(), label=ref, source_kind="crm_record", source_ref=ref, window_days=window)


async def _meeting(session, account, status="scheduled", internal=False, days=-3, workspace="sales"):
    await session.execute(text("INSERT INTO meetings (id, title, status, meeting_type, company_id, is_internal, workspace, scheduled_at, created_at, updated_at, manually_linked, we_accepted) "
                               "VALUES (:i, 'Call', :s, 'discovery', :c, :n, :w, :at, now(), now(), false, false)"),
                          {"i": uuid.uuid4(), "s": status, "c": account, "n": internal, "w": workspace, "at": utc_now_naive() + timedelta(days=days)})


async def test_tier_1_counts_only_live_real_tier_1_accounts_and_engagement_is_any_signal_or_reply(db_session):
    a = await make_account(db_session, name="Alpha", abm_tier="tier_1")
    b = await make_account(db_session, name="Beta", abm_tier="tier_1")
    await make_account(db_session, name="Gamma", abm_tier="tier_1")
    await make_account(db_session, name="ZZ TEST Co", abm_tier="tier_1")
    await make_account(db_session, name="Gone", abm_tier="tier_1", deleted_at=utc_now_naive())
    await make_account(db_session, name="Tier two", abm_tier="tier_2")
    contact = await make_prospect(db_session, b)
    db_session.add_all([IntentSignalRecord(company_id=a, created_at=utc_now_naive() - timedelta(days=2), source="intent_agent"),
                        IntentSignalRecord(company_id=a, created_at=utc_now_naive() - timedelta(days=3)),  # the same account twice counts once
                        IntentSignalRecord(company_id=await make_account(db_session, name="Outsider"), created_at=utc_now_naive())])
    await db_session.execute(text("INSERT INTO activities (id, contact_id, type, source, created_at, metadata) VALUES (:i, :c, 'email', 'email_reply', now(), '{}')"), {"i": uuid.uuid4(), "c": contact})
    await db_session.commit()
    assert (await crm_readers.tier1_approved(db_session, _tile("tier1_approved")))[0] == 3
    engaged = await crm_readers.tier1_engaged(db_session, _tile("tier1_engaged"))
    assert engaged[0] == 2 and "any signal or reply" in engaged[1]
    old = IntentSignalRecord(company_id=a, created_at=utc_now_naive() - timedelta(days=90))
    db_session.add(old)
    await db_session.commit()
    assert (await crm_readers.tier1_engaged(db_session, _tile("tier1_engaged", window=1)))[0] == 1  # only the reply today; signals are older than a day


async def test_meetings_count_held_or_booked_and_leave_out_cancelled_internal_and_partner_ones(db_session):
    a = await make_account(db_session, name="Alpha", abm_tier="tier_1")
    other = await make_account(db_session, name="Other")
    for kwargs in ({}, {"status": "completed", "days": -10}, {"days": 5}, {"status": "cancelled"}, {"internal": True}, {"workspace": "partner"}, {"days": -90}):
        await _meeting(db_session, a, **kwargs)
    await _meeting(db_session, other)
    await db_session.commit()
    assert (await crm_readers.tier1_meetings(db_session, _tile("tier1_meetings")))[0] == 3  # scheduled, completed, booked ahead


async def test_pipeline_is_open_deals_in_thousands_one_currency_and_no_value_otherwise(db_session):
    a = await make_account(db_session, name="Alpha", abm_tier="tier_1")
    assert await crm_readers.tier1_pipeline(db_session, _tile("tier1_pipeline")) is None  # nothing to sum is no value, not zero
    await make_deal(db_session, a, stage="demo_done", value=400000, currency_code="USD")
    await make_deal(db_session, a, name="Two", stage="commercial_negotiation", value=250000, currency_code="USD")
    await make_deal(db_session, a, name="Won", stage="closed_won", value=999000, currency_code="USD")
    await make_deal(db_session, a, name="Lost", stage="closed_lost", value=999000, currency_code="USD")
    await db_session.commit()
    value, source, _ = await crm_readers.tier1_pipeline(db_session, _tile("tier1_pipeline"))
    assert value == 650 and "USD thousand" in source
    await make_deal(db_session, a, name="Euro", stage="demo_done", value=1000, currency_code="EUR")
    await db_session.commit()
    assert await crm_readers.tier1_pipeline(db_session, _tile("tier1_pipeline")) is None  # never summed across currencies


async def test_customers_with_approved_facts_permissions_and_references_are_counted_once_each(db_session):
    a, b, c = [await make_account(db_session, name=n) for n in ("Alpha", "Beta", "Gamma")]
    ghost = await make_account(db_session, name="ZZ TEST Customer")
    today = date.today()
    db_session.add_all([
        ClientFactRecord(account_id=a, kind="number", claim="Cut onboarding by 40%", status="approved"), ClientFactRecord(account_id=a, kind="number", claim="Second", status="approved"),
        ClientFactRecord(account_id=b, kind="number", claim="Old", status="approved", expires_on=today - timedelta(days=1)), ClientFactRecord(account_id=c, kind="number", claim="Draft", status="draft"),
        ClientFactRecord(account_id=ghost, kind="number", claim="Test", status="approved"),
        ClientPermissionRecord(account_id=a, kind="logo", status="granted"), ClientPermissionRecord(account_id=a, kind="case_study", status="granted"),
        ClientPermissionRecord(account_id=b, kind="logo", status="requested"), ClientPermissionRecord(account_id=c, kind="quote", status="granted"),
        ClientPermissionRecord(account_id=b, kind="reference", status="granted"), ClientPermissionRecord(account_id=c, kind="reference", status="granted", expires_on=today - timedelta(days=2)),
    ])
    await db_session.commit()
    assert (await crm_readers.approved_facts_stories(db_session, _tile("approved_facts_stories")))[0] == 1
    assert (await crm_readers.client_permissions_may_name(db_session, _tile("client_permissions_may_name")))[0] == 1
    assert (await crm_readers.reference_pool(db_session, _tile("reference_pool")))[0] == 1


async def test_expansion_plays_opened_in_the_window(db_session):
    a = await make_account(db_session, name="Alpha")
    first, second = ExpansionMilestoneRecord(account_id=a, kind="go_live", title="Go live"), ExpansionMilestoneRecord(account_id=a, kind="milestone", title="Second")
    db_session.add_all([first, second])
    await db_session.flush()
    db_session.add_all([ExpansionPlayRecord(account_id=a, milestone_id=first.id, title="Now", created_at=utc_now_naive() - timedelta(days=2)),
                        ExpansionPlayRecord(account_id=a, milestone_id=second.id, title="Old", created_at=utc_now_naive() - timedelta(days=80))])
    await db_session.commit()
    assert (await crm_readers.expansion_opened(db_session, _tile("expansion_opened")))[0] == 1


async def test_a_crm_record_tile_needs_a_known_reader_and_shows_its_counted_value_with_its_source(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    await make_account(db_session, name="Alpha", abm_tier="tier_1")
    await db_session.commit()
    url = f"{BASE}/motions/be-found/tiles"
    listing = (await api.get(url, headers=ceo)).json()
    assert "crm_record" in listing["kinds"] and "tier1_approved" in listing["crm_readers"]
    assert (await api.post(url, json={"label": "Bad", "source_kind": "crm_record", "source_ref": "nope"}, headers=ceo)).status_code == 422
    assert (await api.post(url, json={"label": "Bad", "source_kind": "crm_record"}, headers=ceo)).status_code == 422
    made = await api.post(url, json={"label": "Tier 1 accounts approved", "source_kind": "crm_record", "source_ref": "tier1_approved", "target": 40}, headers=ceo)
    assert made.status_code in (200, 201)
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    tile = next(t for t in page["tiles"] if t["label"] == "Tier 1 accounts approved")
    assert tile["value"] == 1 and "Tier 1 field" in tile["source"] and tile["target"] == 40
    assert (await api.post(url, json={"label": "x", "source_kind": "crm_record", "source_ref": "tier1_approved"}, headers=plain)).status_code == 403


async def test_the_loader_creates_the_tiles_that_now_have_a_reader(db_session):
    from gtm.modules.marketing_plan import seed_tiles

    await seed.apply(db_session, dry_run=False)
    await seed_sources.apply(db_session, dry_run=False)  # the lead tiles resolve their lead source by name
    report = await seed_tiles.apply(db_session, dry_run=True)
    assert report["tile counts"]["to create"] == 28 and report["tile counts"]["to create, no source yet"] == 5
    assert {t["label"] for t in report["tiles"] if t["action"] == "create" and t["kind"] == "crm_record"} >= {"Tier 1 accounts approved", "Meetings from Tier 1", "Reference customers"}
    assert tile_values.COMPUTED >= {"crm_record"} and MotionRecord
