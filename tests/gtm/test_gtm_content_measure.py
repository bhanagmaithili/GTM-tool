"""S3 Measure card: numbers uploaded for a posted piece's asset, 'No data yet' instead of zero, site totals for context only, read only, and the leaks."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select

from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.metrics_parse import week_of
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_posting import _approved

BASE = "/api/v2/content-pieces"


async def _posted(api, db_session, kind="post", url="https://www.linkedin.com/posts/measure-1"):
    pid, author, mine, approver, theirs = await _approved(api, db_session, kind=kind)
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    done = (await api.post(f"{BASE}/{pid}/mark-posted", headers=mine, json={"url": url})).json()
    return pid, done, mine


async def test_a_piece_not_yet_posted_has_no_numbers_and_says_so(api, db_session):
    pid, _, mine, _, _ = await _approved(api, db_session)
    card = (await api.get(f"{BASE}/{pid}/measure", headers=mine)).json()
    assert (card["state"], card["metrics"], card["site"]) == ("not_posted", [], [])


async def test_uploaded_numbers_are_added_up_and_a_number_nobody_uploaded_is_not_a_zero(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    week = week_of(datetime.fromisoformat(done["posted_at"]).date())
    asset = uuid.UUID(done["asset_id"])
    for metric, value in (("impressions", "1000"), ("clicks", "40")):
        db_session.add(AssetMetric(asset_id=asset, week_start=week, source="linkedin", metric=metric, value=Decimal(value)))
    await db_session.commit()
    card = (await api.get(f"{BASE}/{pid}/measure", headers=mine)).json()
    by = {m["metric"]: m for m in card["metrics"]}
    assert card["state"] == "ready" and Decimal(by["impressions"]["value"]) == 1000 and Decimal(by["clicks"]["value"]) == 40
    for missing in ("reactions", "comments", "shares", "engagement_rate"):
        assert by[missing]["value"] is None and by[missing]["note"].startswith("No data yet")  # never 0


async def test_numbers_from_before_it_was_posted_or_credited_to_an_author_are_left_out(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    asset = uuid.UUID(done["asset_id"])
    db_session.add(AssetMetric(asset_id=asset, week_start=week_of(datetime.fromisoformat(done["posted_at"]).date()).replace(year=2025), source="linkedin", metric="impressions", value=Decimal("99")))
    db_session.add(AssetMetric(asset_id=asset, author_id=await make_user(db_session, role="marketing"), week_start=week_of(datetime.fromisoformat(done["posted_at"]).date()), source="linkedin", metric="impressions", value=Decimal("77")))
    await db_session.commit()
    by = {m["metric"]: m for m in (await api.get(f"{BASE}/{pid}/measure", headers=mine)).json()["metrics"]}
    assert by["impressions"]["value"] is None


async def test_site_totals_come_beside_the_piece_and_a_missing_total_says_no_data(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    week = week_of(datetime.fromisoformat(done["posted_at"]).date())
    db_session.add(AssetMetric(asset_id=uuid.UUID(done["asset_id"]), week_start=week, source="linkedin", metric="impressions", value=Decimal("500")))
    db_session.add(MetricValueRecord(metric_key="linkedin_company_impressions", value=Decimal("5000"), as_of=datetime(2026, 11, 15), source="LinkedIn export"))
    await db_session.commit()
    site = {s["key"]: s for s in (await api.get(f"{BASE}/{pid}/measure", headers=mine)).json()["site"]}
    assert Decimal(site["linkedin_company_impressions"]["value"]) == 5000 and Decimal(site["linkedin_company_impressions"]["piece_share"]) == Decimal("10.0")
    assert site["linkedin_company_impressions"]["target"] is None  # no tile, no invented target
    assert site["linkedin_inbound_messages"]["value"] is None and site["linkedin_inbound_messages"]["note"].startswith("No data yet")


async def test_the_card_only_reads(api, db_session):
    pid, done, mine = await _posted(api, db_session)
    before = [(await db_session.scalar(select(func.count()).select_from(t))) for t in (AssetMetric.__table__, MetricValueRecord.__table__)]
    await api.get(f"{BASE}/{pid}/measure", headers=mine)
    after = [(await db_session.scalar(select(func.count()).select_from(t))) for t in (AssetMetric.__table__, MetricValueRecord.__table__)]
    assert before == after


async def test_nobody_outside_marketing_reads_the_card_in_any_workspace(api, db_session):
    pid, _, mine = await _posted(api, db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.get(f"{BASE}/{pid}/measure", headers=headers)).status_code == 403
    assert (await api.get(f"{BASE}/{uuid.uuid4()}/measure", headers=mine)).status_code == 404
