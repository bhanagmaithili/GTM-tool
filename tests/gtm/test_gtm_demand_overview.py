"""Demand gen Overview: each stage counts the people who entered it in the period (India time), the MQL split groups small channels into Other, spend is US dollars only and cost per MQL divides it by the MQLs of the channels that have spend."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from gtm.modules.demand_overview import service
from gtm.modules.deals.models import StageHistoryRecord
from gtm.modules.lead_scoring import service as scoring
from gtm.modules.marketing_ads.models import AdExportRecord
from tests.gtm.factories import make_deal
from tests.gtm.test_gtm_lead_scoring import _lead
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/demand-overview"
LINKEDIN = {"touch_channel": "LinkedIn Ads", "touch_group": "Paid", "li_fat_id": "AQX1"}
GOOGLE = {"touch_channel": "Google Ads", "touch_group": "Paid", "gclid": "g1"}
ORGANIC = {"touch_channel": "Google", "touch_group": "Organic search"}


def now():
    return datetime.utcnow()


async def _lead_in(db_session, company, attribution, *, days_ago=2, mql=True, **kw):
    lead = await _lead(db_session, company=company, **({} if mql else {"title": "Marketing Manager", "lead_type": "other", "employees": 20, "arr": None}), **kw)
    lead.attribution = attribution
    lead.received_at = now() - timedelta(days=days_ago)
    await db_session.flush()
    await scoring.score_lead(db_session, lead, now())
    return lead


def test_the_period_is_counted_in_india_days_and_small_slices_join_other():
    first, last, start, end = service.period_of(30, datetime(2026, 12, 4, 20, 0))  # 20:00 UTC is already 5 Dec in India
    assert str(last) == "2026-12-05" and str(first) == "2026-11-06" and start == datetime(2026, 11, 5, 18, 30) and end == datetime(2026, 12, 5, 18, 30)
    split = service._split([("Google Ads", "Paid", 60), ("LinkedIn Ads", "Paid", 30), ("Quora", "Organic social", 4), ("Medium", "Organic social", 3), ("Direct", "Direct", 0)])
    assert [(s["channel"], s["pct"]) for s in split] == [("Google Ads", 61.9), ("LinkedIn Ads", 30.9), ("Other", 7.2)] and [m["channel"] for m in split[-1]["members"]] == ["Quora", "Medium"]
    assert service._split([]) == [] and service._div(Decimal("100"), 0) is None and service._div(None, 3) is None and service._div(Decimal("100"), 3) == Decimal("33.33")


async def test_the_overview_counts_leads_mqls_sqls_and_the_split_and_bands_for_the_period(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing", name="Harika")
    a = await _lead_in(db_session, "Aco", LINKEDIN)
    await _lead_in(db_session, "Bco", GOOGLE)
    await _lead_in(db_session, "Cco", ORGANIC, mql=False)
    await _lead_in(db_session, "Oldco", GOOGLE, days_ago=60)  # arrived before the period: not a new lead in it
    deal = await make_deal(db_session, a.account_id, stage="demo_done", value=Decimal("40000"))
    db_session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal, to_stage="demo_done", changed_at=now() - timedelta(days=1)))
    await db_session.commit()
    resp = await api.get(BASE, params={"days": 30}, headers=harika)
    assert resp.status_code == 200, resp.text[:600]
    got = resp.json()
    f = got["funnel"]
    assert (f["leads"], f["mqls"], f["sqls"], f["mql_accounts"]) == (3, 2, 1, 2)
    assert {s["channel"]: s["count"] for s in got["split"]["mqls"]} == {"LinkedIn Ads": 1, "Google Ads": 1} and {s["channel"] for s in got["split"]["leads"]} == {"LinkedIn Ads", "Google Ads", "Google"}
    bands = {b["key"]: b["count"] for b in got["bands"]}
    assert bands["hot"] == 2 and bands["p2_low_priority"] == 1 and bands["pushed"] == 0  # the lead that arrived before the period is not in the period's bands
    assert [g["group"] for g in got["groups"]] == ["Paid", "Organic search"] and got["groups"][0]["subtotal"]["mqls"] == 2
    assert got["targets"]["mqls"] == 1485 and got["fiscal_year"]["mqls"] >= 2
    assert {r["name"] for r in got["handoff"]} == {"Jo Lee"} and len(got["handoff"]) == 3 - 0 - 1  # the two MQLs of the period and the older one, which is still waiting
    assert (await api.get(BASE, params={"days": 30, "band": "hot"}, headers=harika)).status_code == 200
    assert (await api.get(BASE, params={"days": 15}, headers=harika)).status_code == 422
    assert (await api.put(f"{BASE}/targets", json={"fiscal_year": "FY26-27", "mqls": 1500, "pipeline_usd": 1, "closed_won": 2}, headers=harika)).status_code == 403
    assert (await api.put(f"{BASE}/targets", json={"fiscal_year": "FY26-27", "mqls": 1500, "pipeline_usd": 16000000, "closed_won": 30}, headers=h)).json()["mqls"] == 1500
    assert (await api.get(BASE, headers=harika)).json()["targets"]["mqls"] == 1500


async def test_cost_per_mql_divides_us_dollar_spend_by_the_mqls_of_channels_with_spend_and_leaves_other_currencies_out(api, db_session):
    _, harika = await _person(db_session, "marketing", name="Harika")
    await _lead_in(db_session, "Aco", LINKEDIN)
    await _lead_in(db_session, "Bco", {**LINKEDIN, "li_fat_id": "AQX2"})
    await _lead_in(db_session, "Gco", GOOGLE)  # a paid channel with no spend: not in the cost
    today = (now() - timedelta(days=3)).date().isoformat()
    db_session.add(AdExportRecord(id=uuid.uuid4(), platform="linkedin", file_name="li.csv", rows=[
        {"date": today, "campaign": "A", "spend": "300.00", "currency": "USD", "impressions": 1, "clicks": 1, "conversions": 0},
        {"date": today, "campaign": "B", "spend": "150.00", "currency": "USD", "impressions": 1, "clicks": 1, "conversions": 0},
        {"date": today, "campaign": "C", "spend": "999.00", "currency": "EUR", "impressions": 1, "clicks": 1, "conversions": 0}], totals={}, status="stored"))
    await db_session.commit()
    got = (await api.get(BASE, headers=harika)).json()
    assert got["spend"]["total"] == "450.00" and got["spend"]["cost_per_mql"] == "225.00" and got["spend"]["left_out_currencies"] == ["EUR"]  # 450 spent on 2 LinkedIn MQLs; Google's MQL has no spend and EUR is never added
    paid = next(g for g in got["groups"] if g["group"] == "Paid")
    li = next(r for r in paid["rows"] if r["channel"] == "LinkedIn Ads")
    google = next(r for r in paid["rows"] if r["channel"] == "Google Ads")
    assert li["spend"] == "450.00" and li["cost_per_mql"] == "225.00" and google["spend"] is None and google["cost_per_mql"] is None  # blank where a channel has no spend
