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
    return InboundLeadRecord(source="api", status="accepted", received_at=datetime.now(timezone.utc), attribution=kw.pop("attribution", {}), **kw)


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
            field, _ = parse_key(key)
            assert field in KEY_FIELDS, name
        assert (key is None) or name not in spec["records"]
    await seed.apply(db_session, dry_run=False)
    await seed_sources.apply(db_session, dry_run=False)
    first = await seed_tiles.apply(db_session, dry_run=False)
    assert first["rule counts"]["rules to set"] == 6
    mapped = {s.source: s.attribution_key for s in (await db_session.scalars(select(SourceRecord))).all() if s.attribution_key}
    assert mapped["LinkedIn lead forms on ads"] == "channel=linkedin_ads:*" and mapped["Content downloads (Big Book, Go-Lives and Oh-Nos)"] == "lead_type=content_download" and len(mapped) == 6
    again = await seed_tiles.apply(db_session, dry_run=True)
    assert again["rule counts"]["rules already mapped"] == 6
