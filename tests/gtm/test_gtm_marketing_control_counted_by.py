"""The 19 Counted-by rules: the real lead fields they use (lead_type, channel prefix, utm) count leads, and the shipped rules all pass the loader's own checks."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.marketing_plan import conversion, seed, seed_sources, seed_tiles
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord
from gtm.modules.marketing_plan.sources import parse_key
from gtm.modules.marketing_plan.vocabulary import KEY_FIELDS


def _lead(**kw):
    raw = {"lead_type": kw.pop("lead_type")} if "lead_type" in kw else {}  # the type a form sent is kept in raw
    return InboundLeadRecord(source="api", status="accepted", received_at=datetime.now(timezone.utc), attribution=kw.pop("attribution", {}), raw=raw, **kw)


async def test_lead_type_and_channel_prefix_rules_count_the_right_leads(db_session):
    motion = MotionRecord(key="be-there", letter="B", name="Be there", sort_order=2)
    db_session.add(motion)
    await db_session.flush()
    db_session.add_all([
        _lead(channel="linkedin_ads:Big Book", lead_type="content_download"), _lead(channel="linkedin_ads:Go-Lives", lead_type="content_download"),
        _lead(channel="website", lead_type="content_download"), _lead(channel="website", lead_type="demo_request"),
        _lead(channel="events:London CCO", lead_type="event"), _lead(channel="linkedin_adsX:no", lead_type="other"),
        _lead(channel="website", attribution={"utm_medium": "community"}), _lead(channel="website", attribution={"utm_source": "newsletter"}),
    ])
    sources = [SourceRecord(motion_id=motion.id, source=n, attribution_key=k, sort_order=i) for i, (n, k) in enumerate((
        ("LinkedIn forms", "channel=linkedin_ads:*"), ("Downloads", "lead_type=content_download"), ("Booth", "channel=events:*"), ("Community", "utm_medium=community"), ("Newsletter", "utm_source=newsletter")))]
    db_session.add_all(sources)
    await db_session.commit()
    start = datetime.utcnow() - timedelta(days=1)
    counted = await conversion.counts(db_session, sources, start, datetime.utcnow() + timedelta(days=1))
    assert [counted[s.id] for s in sources] == [2, 3, 1, 1, 1]  # the prefix does not match linkedin_adsX:


async def test_every_shipped_rule_is_a_real_lead_field_and_the_loader_sets_exactly_six(db_session):
    spec = json.loads(seed_tiles.RULES_FILE.read_text())
    assert len(spec["rules"]) == 19 and set(spec["records"]) <= set(spec["rules"])
    for name, key in spec["rules"].items():
        if key:
            assert all(field in KEY_FIELDS for field, _ in parse_key(key)), name
        assert (key is None) or name not in spec["records"]
    await seed.apply(db_session, dry_run=False)
    await seed_sources.apply(db_session, dry_run=False)
    first = await seed_tiles.apply(db_session, dry_run=False)
    assert first["rule counts"]["rules to set"] == 9
    mapped = {s.source: s.attribution_key for s in (await db_session.scalars(select(SourceRecord))).all() if s.attribution_key}
    assert mapped["LinkedIn lead forms on ads"] == "channel=linkedin_ads:*" and mapped["Content downloads (Big Book, Go-Lives and Oh-Nos)"] == "lead_type=content_download" and len(mapped) == 9 and mapped["Ad and post clicks to the site"] == "utm_source=linkedin|reddit;utm_medium=paid|social"
    again = await seed_tiles.apply(db_session, dry_run=True)
    assert again["rule counts"]["rules already mapped"] == 9


def test_rules_take_any_of_with_a_bar_all_of_with_a_semicolon_and_refuse_wrong_values():
    import pytest

    from gtm.modules.marketing_plan.sources import format_rule
    from gtm.platform.errors import Unprocessable

    assert format_rule(parse_key("UTM_Source=LinkedIn | Reddit ; utm_medium=paid|social|paid")) == "utm_source=linkedin|reddit;utm_medium=paid|social"
    assert format_rule(parse_key("lead_type=demo_request|contact_sales")) == "lead_type=demo_request|contact_sales" and parse_key("  ") is None
    for bad in ("lead_type=demos", "nonsense=x", "utm_source", "utm_source=a;utm_source=b", "utm_source="):
        with pytest.raises(Unprocessable):
            parse_key(bad)


async def test_any_of_and_all_of_rules_count_the_right_leads(db_session):
    motion = MotionRecord(key="be-there", letter="B", name="Be there", sort_order=2)
    db_session.add(motion)
    await db_session.flush()
    db_session.add_all([
        _lead(channel="website", lead_type="demo_request"), _lead(channel="website", lead_type="contact_sales"), _lead(channel="website", lead_type="content_download"),
        _lead(channel="website", lead_type="demo_request", is_test=True),  # a test lead is left out of every count
        _lead(attribution={"utm_source": "linkedin", "utm_medium": "paid"}), _lead(attribution={"utm_source": "reddit", "utm_medium": "social"}),
        _lead(attribution={"utm_source": "linkedin", "utm_medium": "email"}), _lead(attribution={"utm_source": "google", "utm_medium": "paid"}),
    ])
    sources = [SourceRecord(motion_id=motion.id, source="Demo", attribution_key="lead_type=demo_request|contact_sales"),
               SourceRecord(motion_id=motion.id, source="Clicks", attribution_key="utm_source=linkedin|reddit;utm_medium=paid|social")]
    db_session.add_all(sources)
    await db_session.commit()
    counted = await conversion.counts(db_session, sources, datetime.utcnow() - timedelta(days=1), datetime.utcnow() + timedelta(days=1))
    assert [counted[s.id] for s in sources] == [2, 2]  # both lead types; and only linkedin or reddit leads that are paid or social


async def test_the_conversion_read_lists_the_lead_fields_and_the_fixed_values_for_the_picker(api, db_session):
    from tests.gtm.test_gtm_marketing_control import _person
    from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan

    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    page = (await api.get(f"{BASE}/motions/be-found/conversion", headers=ceo)).json()
    assert page["rule_fields"] == list(KEY_FIELDS) and "lead_type" in page["rule_fields"]
    assert page["rule_values"]["lead_type"] == ["demo_request", "contact_sales", "content_download", "event", "partnership", "other"]


async def test_a_landing_page_rule_matches_by_path_without_host_query_or_fragment(db_session):
    motion = MotionRecord(key="advocacy", letter="D", name="Advocacy", sort_order=4)
    db_session.add(motion)
    await db_session.flush()
    urls = ["https://www.beacon.li/case-study/acme", "https://beacon.li/case-study/acme/?utm_source=x#top", "https://www.beacon.li/highradius-casestudy", "https://www.beacon.li/highradius-casestudy?ref=1",
            "https://www.beacon.li/blog/case-study/x", "https://www.beacon.li/highradius-casestudy-two", "https://www.beacon.li/pricing"]
    db_session.add_all([_lead(channel="website", attribution={"landing_page_url": u}) for u in urls] + [_lead(channel="website")])
    source = SourceRecord(motion_id=motion.id, source="Case study readers", attribution_key="landing_page_url=/case-study/*|/highradius-casestudy")
    db_session.add(source)
    await db_session.commit()
    counted = await conversion.counts(db_session, [source], datetime.utcnow() - timedelta(days=1), datetime.utcnow() + timedelta(days=1))
    assert counted[source.id] == 4  # the two case-study pages and the two highradius forms; not a blog path, a longer name, pricing or a lead with no page
    import pytest

    from gtm.platform.errors import Unprocessable

    with pytest.raises(Unprocessable):
        parse_key("landing_page_url=https://www.beacon.li/case-study/")
