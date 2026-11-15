"""Partnerships' pipeline by close date: partner deals only, cut by the p_* stages, with the Sales forecast unchanged beside it."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.analytics.forecast import bounds
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

pytestmark = pytest.mark.asyncio


async def _seed(session):
    today = utc_now_naive().date()
    ae = await make_user(session, role="ae", name="Pia Partner")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": ae})
    account = await make_account(session, name="Devsinc", domain="devsinc.example")
    sales_ae = await make_user(session, role="ae", name="Sam Sales")
    mid = today  # in this month, not yet passed
    pilot = await make_deal(session, account, name="Devsinc - Partnership", stage="p_pilot_live", workspace="partner", assigned_to_id=ae, value=50000, close_date=mid)
    await make_deal(session, account, name="Mako - Partnership", stage="p_agreement", workspace="partner", assigned_to_id=ae, value=20000, first_year_acv=30000, close_date=mid)
    await make_deal(session, account, name="Late - Partnership", stage="p_pilot_live", workspace="partner", assigned_to_id=ae, value=1000, close_date=today - timedelta(days=40))
    await make_deal(session, account, name="Undated - Partnership", stage="p_identified", workspace="partner", assigned_to_id=ae)
    await make_deal(session, account, name="Parked - Partnership", stage="p_on_hold", workspace="partner", assigned_to_id=ae, value=9999, close_date=mid)  # closed group: not open
    await make_deal(session, account, name="Sales deal", stage="poc_wip", workspace="sales", assigned_to_id=sales_ae, value=70000, close_date=mid)
    await make_deal(session, account, name="Partner holding a Sales stage", stage="poc_wip", workspace="partner", assigned_to_id=ae, value=5555, close_date=mid)  # not a p_* stage
    await session.commit()
    return ae, sales_ae, pilot, today


def _headers(user, role="ae", partner=True):
    return {**bearer(token_for(user, role)), **({workspace.HEADER: "partner"} if partner else {})}


async def test_partner_close_date_counts_open_partner_deals_by_p_stage_and_ae_and_ignores_sales_rows(api, db_session):
    ae, _sales_ae, pilot, today = await _seed(db_session)

    body = (await api.get("/api/v2/analytics/partners/close-date", params={"period": "month"}, headers=_headers(ae))).json()

    assert {d["name"] for d in body["deals"]} == {"Devsinc - Partnership", "Mako - Partnership"}  # no Sales deal, no on-hold, no Sales-stage deal
    assert body["total"]["value"] == 80000.0  # first-year ACV (30000) where a deal has it, else its value
    by_stage = {row["key"]: row for row in body["by_stage"]}
    assert (by_stage["p_pilot_live"]["deals"], by_stage["p_agreement"]["value"]) == (1, 30000.0)
    assert all(key.startswith("p_") for key in by_stage) and "p_on_hold" not in by_stage and "poc_wip" not in by_stage
    assert [row["label"] for row in body["by_owner"]] == ["Pia Partner"] and body["by_owner"][0]["value"] == sum(r["value"] for r in body["by_stage"])
    assert {d["name"] for d in body["overdue"]} == {"Late - Partnership"} and body["undated"] == 1
    assert str(pilot) in {d["id"] for d in body["deals"]}
    assert body["start"] == bounds("month", 0, today)[0].isoformat()


async def test_partner_close_date_period_all_and_later_months(api, db_session):
    ae, *_ = await _seed(db_session)

    everything = (await api.get("/api/v2/analytics/partners/close-date", params={"period": "all"}, headers=_headers(ae))).json()
    later = (await api.get("/api/v2/analytics/partners/close-date", params={"period": "month", "offset": 3}, headers=_headers(ae))).json()

    assert everything["start"] is None and len(everything["deals"]) == 3  # the late one counts when every date is shown
    assert later["deals"] == [] and later["total"]["value"] == 0


async def test_partner_close_date_is_for_the_partnerships_team_and_sales_forecast_is_unchanged(api, db_session):
    ae, sales_ae, _pilot, today = await _seed(db_session)

    assert (await api.get("/api/v2/analytics/partners/close-date", headers=_headers(sales_ae, partner=False))).status_code == 403
    forecast = (await api.get("/api/v2/analytics/forecast", params={"period": "month"}, headers=bearer(token_for(sales_ae, "ae")))).json()
    assert {d["name"] for d in forecast["deals"]} == {"Sales deal"}  # Sales still sees only its own deal, none of the partner ones
    assert forecast["by_stage"][0]["key"] == "poc_wip" and forecast["by_stage"][0]["value"] == 70000.0
    assert date.fromisoformat(forecast["start"]) == bounds("month", 0, today)[0]
