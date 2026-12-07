"""Campaigns and spend: platform numbers from the uploaded exports (overlapping uploads count once, a row spanning days is spread over them), CRM numbers placed by utm_campaign, ad groups and ads under their campaign, and the people who match no campaign listed apart."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from gtm.modules.demand_overview import spend
from gtm.modules.marketing_ads.models import AdExportRecord
from tests.gtm.test_gtm_demand_overview import LINKEDIN, _lead_in, now
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/demand-overview/campaigns"


def _row(day, campaign="Q4 Lead Gen", spend_="100.00", **kw):
    return {"date": day, "campaign": campaign, "campaign_id": kw.pop("campaign_id", "1001"), "spend": spend_, "currency": kw.pop("currency", "USD"), "impressions": kw.pop("impressions", 10000), "clicks": kw.pop("clicks", 100), "conversions": kw.pop("conversions", 5), **kw}


def _export(rows, platform="linkedin", created=None):
    return AdExportRecord(id=uuid.uuid4(), platform=platform, file_name="x.csv", rows=rows, totals={}, status="stored", **({"created_at": created} if created else {}))


async def test_the_same_days_uploaded_twice_count_once_the_newest_upload_wins_and_a_range_is_spread_over_its_days(db_session):
    day = (now() - timedelta(days=5)).date()
    old = _export([_row(day.isoformat(), spend_="100.00")], created=datetime.now(UTC) - timedelta(days=2))
    new = _export([_row(day.isoformat(), spend_="120.00")], created=datetime.now(UTC) - timedelta(days=1))
    db_session.add_all([old, new])
    await db_session.flush()
    rows, skipped, _ = await spend.ad_rows(db_session, day - timedelta(days=1), day + timedelta(days=1))
    assert [r.spend for r in rows] == [Decimal("120.00")] and skipped == []
    ranged = _export([_row(day.isoformat(), campaign="Whole month", campaign_id=None, spend_="300.00", date_end=(day + timedelta(days=9)).isoformat(), clicks=100, impressions=1000)])
    db_session.add(ranged)
    await db_session.flush()
    part, _, _ = await spend.ad_rows(db_session, day, day + timedelta(days=4))  # 5 of the row's 10 days are inside the period
    month = next(r for r in part if r.campaign == "Whole month")
    assert month.spend == Decimal("150.00") and month.clicks == Decimal("50") and month.impressions == Decimal("500")
    assert not [r for r in (await spend.ad_rows(db_session, day + timedelta(days=20), day + timedelta(days=25)))[0] if r.campaign == "Whole month"]  # outside the row's days: nothing


async def test_a_campaign_shows_platform_numbers_beside_the_crm_numbers_placed_by_utm_and_the_unmatched_are_listed_apart(api, db_session):
    _, harika = await _person(db_session, "marketing", name="Harika")
    day = (now() - timedelta(days=3)).date().isoformat()
    db_session.add(_export([
        _row(day, ad_group="Retargeting", ad="Video A", spend_="60.00", clicks=60, impressions=6000, conversions=2),
        _row(day, ad_group="Retargeting", ad="Video B", spend_="40.00", clicks=40, impressions=4000, conversions=1),
        _row(day, campaign="Other campaign", campaign_id="1002", spend_="50.00", clicks=10, impressions=500, conversions=0),
        _row(day, campaign="EUR campaign", campaign_id="1003", spend_="999.00", currency="EUR"),
    ]))
    await _lead_in(db_session, "Aco", {**LINKEDIN, "utm_campaign": "q4-lead gen"})  # matches by name, ignoring case and punctuation
    await _lead_in(db_session, "Bco", {**LINKEDIN, "li_fat_id": "2", "utm_campaign": "1001"}, mql=False)  # matches by the campaign ID
    await _lead_in(db_session, "Cco", {**LINKEDIN, "li_fat_id": "3", "utm_campaign": "mystery"})  # matches no campaign
    await _lead_in(db_session, "Gco", {"touch_channel": "Google Ads", "touch_group": "Paid", "gclid": "g", "utm_campaign": "brand-search"})  # no export for Google
    await _lead_in(db_session, "Oco", {"touch_channel": "Google", "touch_group": "Organic search", "utm_campaign": "q4-lead gen"})  # not paid: never placed on a campaign
    await db_session.commit()
    resp = await api.get(BASE, headers=harika)
    assert resp.status_code == 200, resp.text[:500]
    got = resp.json()
    q4 = next(c for c in got["campaigns"] if c["campaign"] == "Q4 Lead Gen")
    assert q4["platform"] == {"impressions": 10000, "clicks": 100, "spend": "100.00", "ctr": "1.00", "cpc": "1.00", "conversions": "3.0", "conversion_rate": "3.00", "cost_per_conversion": "33.33"}
    assert (q4["crm"]["leads"], q4["crm"]["mqls"], q4["crm"]["cost_per_lead"], q4["crm"]["cost_per_mql"], q4["crm"]["lead_rate"]) == (2, 1, "50.00", "100.00", "2.00") and q4["matched"] is True
    assert [(g["name"], [a["name"] for a in g["ads"]]) for g in q4["ad_groups"]] == [("Retargeting", ["Video A", "Video B"])] and q4["ad_groups"][0]["ads"][0]["platform"]["spend"] == "60.00"
    other = next(c for c in got["campaigns"] if c["campaign"] == "Other campaign")
    assert other["matched"] is False and other["crm"]["leads"] == 0 and other["crm"]["cost_per_lead"] is None and other["ad_groups"] == []  # money spent, no leads: shown, not hidden
    assert [c["campaign"] for c in got["campaigns"]] == ["Q4 Lead Gen", "Other campaign"] and got["left_out_currencies"] == ["EUR"]  # newest spend first; EUR is never added in
    assert {(u["channel"], u["utm_campaign"], u["leads"], u["has_export"]) for u in got["unmatched"]} == {("LinkedIn Ads", "mystery", 1, True), ("Google Ads", "brand-search", 1, False)}
    assert got["totals"]["platform"]["spend"] == "150.00" and got["totals"]["matched_leads"] == 2 and got["totals"]["unmatched_leads"] == 2
    assert (await api.get(BASE, params={"days": 15}, headers=harika)).status_code == 422
