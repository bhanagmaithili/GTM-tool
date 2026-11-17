"""More CRM record readers (signals, permissions, numbers, stories, reviews, reference calls, expansion pipeline, event champions) and the lead readers (leads by source, ads cost per lead);
plus 'No source yet' on a tile that has none."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


from gtm.modules.advocacy.models import AdvocacyAskRecord, ClientPermissionRecord
from gtm.modules.client_facts.models import ClientFactRecord
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.expansion.models import ExpansionMilestoneRecord, ExpansionPlayRecord
from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_plan import crm_lead_readers as lead_readers, crm_more_readers as more, crm_readers
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord, TileRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_deal, make_prospect
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_crm_tiles import _meeting, _tile
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


async def test_signals_acted_on_and_that_led_to_meetings(db_session):
    a, b = await make_account(db_session, name="Alpha", abm_tier="tier_1"), await make_account(db_session, name="Beta", abm_tier="tier_1")
    now = utc_now_naive()
    db_session.add_all([IntentSignalRecord(company_id=a, created_at=now - timedelta(days=5), acted_on_at=now - timedelta(days=5) + timedelta(hours=20)),  # a person marked it acted within 2 days
                        IntentSignalRecord(company_id=b, created_at=now - timedelta(days=5)),
                        IntentSignalRecord(company_id=await make_account(db_session, name="Outsider"), created_at=now - timedelta(days=5))])
    await _meeting(db_session, b, days=-1)  # a meeting 4 days after Beta's signal
    await db_session.commit()
    assert (await more.signals_acted_on(db_session, _tile("signals_acted_on")))[0] == 1  # only Alpha's signal was marked acted within 2 days
    assert (await more.signals_to_meetings(db_session, _tile("signals_to_meetings")))[0] == 1  # only Beta had a meeting follow


async def test_permissions_numbers_stories_reviews_calls_expansion_and_champions(db_session):
    a, b = await make_account(db_session, name="Alpha"), await make_account(db_session, name="Beta")
    today = date.today()
    db_session.add_all([
        ClientPermissionRecord(account_id=a, kind="logo", status="granted"), ClientPermissionRecord(account_id=a, kind="quote", status="granted"), ClientPermissionRecord(account_id=b, kind="reference", status="requested"),
        ClientFactRecord(account_id=a, kind="number", claim="One", status="approved"), ClientFactRecord(account_id=a, kind="number", claim="Two", status="approved"), ClientFactRecord(account_id=b, kind="number", claim="Old", status="approved", expires_on=today - timedelta(days=1)),
        ContentPieceRecord(kind="case_study", title="Story", posted_url="https://example.com/story"), ContentPieceRecord(kind="case_study", title="Draft"), ContentPieceRecord(kind="post", title="Post", posted_url="https://example.com/p"),
        AdvocacyAskRecord(account_id=a, kind="review", status="done", asked_on=today - timedelta(days=9), outcome_on=today - timedelta(days=2)), AdvocacyAskRecord(account_id=a, kind="review", status="asked", asked_on=today),
        AdvocacyAskRecord(account_id=b, kind="reference", status="done", asked_on=today - timedelta(days=9), outcome_on=today - timedelta(days=1)),
        AdvocacyAskRecord(account_id=b, kind="reference", status="done", asked_on=today - timedelta(days=200), outcome_on=today - timedelta(days=150)),
    ])
    milestone = ExpansionMilestoneRecord(account_id=a, kind="go_live", title="Go live")
    db_session.add(milestone)
    await db_session.flush()
    db_session.add(ExpansionPlayRecord(account_id=a, milestone_id=milestone.id, title="Play", status="accepted"))
    await make_deal(db_session, a, stage="demo_done", value=250000, currency_code="USD")
    await make_deal(db_session, b, name="Other", stage="demo_done", value=900000, currency_code="USD")  # no accepted play on Beta
    event = EventRecord(name="Fireside", date_start=today, workspace="sales")
    db_session.add(event)
    await db_session.flush()
    champ = await make_account(db_session, name="Champ Co")
    await make_prospect(db_session, champ, buying_role="champion")
    db_session.add_all([EventAccountRecord(event_id=event.id, account_id=champ, workspace="sales", attending=True), EventAccountRecord(event_id=event.id, account_id=a, workspace="sales", attending=True)])
    await db_session.commit()
    assert (await more.clients_with_permission(db_session, _tile("clients_with_permission")))[0] == 1
    assert (await more.numbers_signed_off(db_session, _tile("numbers_signed_off")))[0] == 2  # approved and unexpired facts, not customers
    assert (await more.stories_live(db_session, _tile("stories_live")))[0] == 1
    assert (await more.reviews_published(db_session, _tile("reviews_published")))[0] == 1
    assert (await more.reference_calls_given(db_session, _tile("reference_calls_given")))[0] == 1  # the 150-day-old one is outside the window
    assert (await more.expansion_pipeline(db_session, _tile("expansion_pipeline")))[0] == 250
    row = await crm_readers.crm_event_readers.event_of(db_session, event.id)
    assert (await more.event_champions(db_session, _tile("x"), row))[0] == 1


async def test_leads_by_source_and_ads_cost_per_lead_use_the_counted_by_rule(db_session):
    motion = MotionRecord(key="be-there", letter="B", name="Be there", sort_order=2)
    db_session.add(motion)
    await db_session.flush()
    ruled, unruled = SourceRecord(motion_id=motion.id, source="LinkedIn ads", attribution_key="channel=linkedin_ads:*"), SourceRecord(motion_id=motion.id, source="Nothing")
    db_session.add_all([ruled, unruled])
    now = datetime.now(timezone.utc)
    db_session.add_all([InboundLeadRecord(source="api", status="accepted", received_at=now, channel="linkedin_ads:A", raw={}, attribution={}), InboundLeadRecord(source="api", status="accepted", received_at=now, channel="linkedin_ads:B", raw={}, attribution={}),
                        InboundLeadRecord(source="api", status="accepted", received_at=now, channel="linkedin_ads:T", raw={}, attribution={}, is_test=True),
                        InboundLeadRecord(source="api", status="accepted", received_at=now - timedelta(days=90), channel="linkedin_ads:old", raw={}, attribution={})])
    await db_session.commit()
    tile = TileRecord(motion_id=motion.id, label="x", source_kind="crm_record", source_ref=f"leads_by_source:{ruled.id}")
    assert (await crm_readers.read(db_session, tile))[0] == 2  # not the test lead, not the old one
    assert await crm_readers.read(db_session, TileRecord(motion_id=motion.id, label="x", source_kind="crm_record", source_ref=f"leads_by_source:{unruled.id}")) is None  # no rule is no value
    cost = TileRecord(motion_id=motion.id, label="c", source_kind="crm_record", source_ref=f"ads_cost_per_lead:{ruled.id}")
    assert await crm_readers.read(db_session, cost) is None  # no ads exports yet
    db_session.add(AdExportRecord(platform="linkedin", file_name="a.csv", rows=[], totals={"by_currency": {"INR": {"spend": 12000}}}, period_from=date.today() - timedelta(days=7), period_to=date.today(), status="ok"))
    await db_session.commit()
    value, source, _ = await crm_readers.read(db_session, cost)
    assert value == 6000 and "INR" in source
    assert crm_readers.valid(f"leads_by_source:{ruled.id}") and not crm_readers.valid("leads_by_source") and lead_readers.SOURCE_READERS


async def test_a_tile_with_no_source_says_so_and_the_lists_offer_the_new_readers(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/tiles"
    listing = (await api.get(url, headers=ceo)).json()
    assert {"signals_acted_on", "event_champions", "leads_by_source", "ads_cost_per_lead"} <= set(listing["crm_readers"]) and "leads_by_source" in listing["source_readers"] and "event_champions" in listing["event_readers"]
    await api.post(url, json={"label": "Typed, no value", "source_kind": "manual"}, headers=ceo)
    await api.post(url, json={"label": "Bound", "source_kind": "crm_record", "source_ref": "numbers_signed_off"}, headers=ceo)
    tiles = {t["label"]: t for t in (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()["tiles"]}
    assert tiles["Typed, no value"]["bound"] is False and tiles["Typed, no value"]["value"] is None
    assert tiles["Bound"]["bound"] is True and tiles["Bound"]["value"] == 0  # a count of nothing is a real 0


async def test_stories_live_says_how_many_are_named_as_the_source_asset_of_a_deal(db_session):
    from gtm.modules.marketing_assets.models import AssetRecord

    a = await make_account(db_session, name="Acme")
    by_id, by_key, unused = AssetRecord(asset_key="story-one", title="One", kind="article"), AssetRecord(asset_key="story-two", title="Two", kind="article"), AssetRecord(asset_key="story-three", title="Three", kind="article")
    db_session.add_all([by_id, by_key, unused])
    await db_session.flush()
    db_session.add_all([ContentPieceRecord(kind="case_study", title=t, posted_url=f"https://example.com/{t}", asset_id=x.id) for t, x in (("one", by_id), ("two", by_key), ("three", unused))]
                       + [ContentPieceRecord(kind="case_study", title="Draft")])
    await make_deal(db_session, a, name="Deal A", marketing_attribution={"asset_id": str(by_id.id)})
    await make_deal(db_session, a, name="Deal B", marketing_attribution={"asset": "STORY-TWO"})  # by the asset key, any case
    await make_deal(db_session, a, name="Deal C", marketing_attribution={"asset": "story-three"}, deleted_at=utc_now_naive())  # a deleted deal does not count
    await db_session.commit()
    value, why, _ = await more.stories_live(db_session, _tile("stories_live"))
    assert value == 3 and "2 of 3 named as the source asset of at least one deal" in why


async def test_referrals_by_listing_counts_directory_leads_and_shows_no_value_with_nothing_to_count(db_session):
    from gtm.modules.directories.models import DirectoryListingRecord
    from gtm.modules.marketing_assets.models import AssetRecord

    tile = _tile("referrals_by_listing")
    assert await more.referrals_by_listing(db_session, tile) is None  # no listing, no directory lead
    asset = AssetRecord(asset_key="g2-listing", title="G2", kind="listing", utm_content="g2-listing")
    db_session.add(asset)
    await db_session.flush()
    db_session.add(DirectoryListingRecord(name="G2", asset_id=asset.id))
    now = datetime.now(timezone.utc)
    mk = lambda content, **kw: InboundLeadRecord(source="api", status="accepted", received_at=now, raw={}, attribution={"utm_source": "directory", "utm_content": content}, **kw)  # noqa: E731
    db_session.add_all([mk("g2-listing"), mk("g2-listing"), mk("some-old-link"),
                        InboundLeadRecord(source="api", status="accepted", received_at=now, raw={}, attribution={"utm_source": "linkedin"}),
                        InboundLeadRecord(source="api", status="accepted", received_at=now - timedelta(days=90), raw={}, attribution={"utm_source": "directory", "utm_content": "g2-listing"})])
    await db_session.commit()
    value, why, _ = await more.referrals_by_listing(db_session, tile)
    assert value == 3 and "across 1 listings" in why and "1 on a link not matched" in why  # 2 on the listing + 1 unmatched; the 90-day-old and the LinkedIn lead are out
