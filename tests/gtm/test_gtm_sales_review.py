"""The Weekly Sales Review, release 1 (Rakesh 14 Nov 2026): windows, who may open it, the deals most likely to close, the pipeline per AE and the speed through it."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.salesreview import likely, pipeline, windows
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


@pytest.mark.parametrize(("kind", "today", "start", "end"), [
    ("last_7_days", date(2026, 11, 11), date(2026, 11, 4), date(2026, 11, 10)),
    ("last_5_business_days", date(2026, 11, 11), date(2026, 11, 4), date(2026, 11, 10)),  # Wed: Tue Mon Fri Thu Wed back
    ("last_5_business_days", date(2026, 11, 9), date(2026, 11, 2), date(2026, 11, 6)),  # Monday: the week just gone
    ("last_week", date(2026, 11, 11), date(2026, 11, 2), date(2026, 11, 8)),  # a Wednesday review shows last Monday to Sunday, never this Monday to Wednesday
    ("last_week", date(2026, 11, 8), date(2026, 10, 26), date(2026, 11, 1)),  # on a Sunday, the week before it
    ("this_month", date(2026, 11, 11), date(2026, 11, 1), date(2026, 11, 11)),
    ("last_month", date(2026, 11, 11), date(2026, 10, 1), date(2026, 10, 31)),
    ("last_month", date(2026, 1, 5), date(2025, 12, 1), date(2025, 12, 31)),
])
def test_the_windows(kind, today, start, end):
    days = windows.of(kind, today)
    assert (days.start, days.end) == (start, end)


def test_five_business_days_skip_the_weekend():
    days = windows.of("last_5_business_days", date(2026, 11, 11))
    assert days.start.weekday() < 5 and days.end.weekday() < 5 and (days.end - days.start).days == 6  # Wed 4 Nov to Tue 10 Nov spans a weekend


def test_a_stall_limit_in_business_days_is_shown_in_calendar_days():
    assert [pipeline.calendar_days(n) for n in (5, 10, 14, 21)] == [7, 14, 20, 30]


def test_the_score_names_what_put_a_deal_where_it_is():
    score, reasons = likely.score_of(6.0, "engaged", "up", 3, "commit", "on_track", [], "positive")
    weak, weak_reasons = likely.score_of(6.0, "gone_quiet", "down", 40, "pipeline", "stalled", ["no buyer", "no next step"], None)
    assert score > weak and any("MEDDPICC says commit" in r for r in reasons) and any("2 risk flags" in r for r in weak_reasons) and any("nothing from the client in 40 days" in r for r in weak_reasons)


async def _world(db):
    admin = await make_user(db, role="ceo", name="Rakesh")
    head = await make_user(db, role="sales_head", name="John")
    ae = await make_user(db, role="ae", name="Ada")
    ae2 = await make_user(db, role="ae", name="Bo")
    sdr = await make_user(db, role="sdr", name="Sam")
    return admin, head, ae, ae2, sdr


async def _deal(db, owner, name, stage, entered_days=10, **columns):
    account = await make_account(db, name=name, domain=f"{name.lower().replace(' ', '')}.example", assigned_to_id=owner)
    return await make_deal(db, account, name=f"{name} - Beacon", stage=stage, assigned_to_id=owner, stage_entered_at=datetime.utcnow() - timedelta(days=entered_days), value=50000, **columns)


async def _get(api, who, path, **params):
    response = await api.get(path, params=params, headers=bearer(who))
    assert response.status_code == 200, response.text
    return response.json()


async def test_only_those_with_the_review_right_open_it(api, db_session):
    admin, head, ae, _, sdr = await _world(db_session)
    for user, role in ((ae, "ae"), (sdr, "sdr")):
        assert (await api.get("/api/v2/sales-review/weekly", headers=bearer(token_for(user, role)))).status_code == 403
    for user, role in ((admin, "ceo"), (head, "sales_head")):
        assert (await api.get("/api/v2/sales-review/weekly", headers=bearer(token_for(user, role)))).status_code == 200


async def test_other_admins_do_not_get_the_review(api, db_session):
    other = await make_user(db_session, role="admin", name="Other admin")
    assert (await api.get("/api/v2/sales-review/weekly", headers=bearer(token_for(other, "admin")))).status_code == 403


async def test_the_deals_most_likely_to_close_are_ranked_with_their_reasons_and_late_stages_are_always_listed(api, db_session):
    admin, _, ae, ae2, _ = await _world(db_session)
    poc = await _deal(db_session, ae, "Poc Co", "poc_wip", entered_days=5)
    quiet = await _deal(db_session, ae2, "Quiet Co", "commercial_negotiation", entered_days=40)
    early = await _deal(db_session, ae, "Early Co", "demo_scheduled")
    await db_session.execute(text("INSERT INTO deal_cycle_state (deal_id, momentum, watch_flags) VALUES (:d, 'on_track', '[]'::jsonb), (:q, 'stalled', CAST(:f AS jsonb))"), {"d": poc, "q": quiet, "f": '["no buyer"]'})
    await db_session.commit()
    body = await _get(api, token_for(admin, "ceo"), "/api/v2/sales-review/weekly")
    names = [deal["name"] for deal in body["likely"]]
    assert names[:2] == ["Poc Co - Beacon", "Quiet Co - Beacon"] and "Early Co - Beacon" not in names  # a later-stage engaged deal first; the early one isn't there
    quiet_row = next(deal for deal in body["likely"] if deal["id"] == str(quiet))
    assert quiet_row["always"] and quiet_row["flags"] == ["no buyer"] and quiet_row["days_in_stage"] == 40 and quiet_row["reasons"]
    assert quiet_row["ae"]["name"] == "Bo" and quiet_row["stage_label"]


async def test_the_pipeline_per_ae_counts_deals_past_the_stage_limit_in_calendar_days_and_what_moved(api, db_session):
    admin, _, ae, _, _ = await _world(db_session)
    await _deal(db_session, ae, "Late Co", "poc_wip", entered_days=30)  # the stage limit is 14 business days, 20 calendar
    await _deal(db_session, ae, "Fresh Co", "poc_wip", entered_days=3)
    body = await _get(api, token_for(admin, "ceo"), "/api/v2/sales-review/weekly")
    row = next(r for r in body["pipeline"] if r["ae"]["name"] == "Ada")
    cell = next(c for c in row["stages"] if c["stage"] == "poc_wip")
    assert (cell["deals"], cell["limit_days"], cell["past_limit"], row["past_limit"]) == (2, 20, 1, 1)
    assert (row["value"], cell["value"]) == (100000, 100000)  # the table's value columns
    assert sorted((d["name"], d["days_in_stage"], d["past_limit"]) for d in row["items"]) == [("Fresh Co - Beacon", 3, False), ("Late Co - Beacon", 30, True)]  # the deals behind each number
    assert all(d["account"] and d["stage_label"] for d in row["items"])


async def test_speed_is_the_median_days_between_two_stages_for_deals_that_moved_in_the_window(api, db_session):
    admin, _, ae, _, _ = await _world(db_session)
    now = datetime.utcnow()
    for index, days in enumerate((4, 8, 20)):  # entered Demo done, then moved to Qualified lead yesterday
        deal = await _deal(db_session, ae, f"Mover {index}", "qualified_lead")
        await db_session.execute(text("INSERT INTO deal_stage_history (id, deal_id, from_stage, to_stage, changed_at) VALUES (gen_random_uuid(), :d, NULL, 'demo_done', :a), (gen_random_uuid(), :d, 'demo_done', 'qualified_lead', :b)"),
                                 {"d": deal, "a": now - timedelta(days=1 + days), "b": now - timedelta(days=1)})
    await db_session.commit()
    body = await _get(api, token_for(admin, "ceo"), "/api/v2/sales-review/weekly", window="last_7_days")
    step = next(s for s in body["speed"] if s["to_stage"] == "qualified_lead")
    assert (step["team"]["moved"], step["team"]["median_days"]) == (3, 8.0) and step["reps"][0]["who"]["name"] == "Ada"


async def test_each_reps_target_comes_from_the_plan_weekly_or_monthly_and_the_window_is_remembered_per_person(api, db_session):
    admin, head, ae, _, sdr = await _world(db_session)
    token = token_for(admin, "ceo")
    resp = await api.put("/api/v2/plan/people", json=[{"user_id": str(ae), "plan_role": "ae", "starts_on": "2025-01-01"}, {"user_id": str(sdr), "plan_role": "sdr", "starts_on": "2025-01-01"}], headers=bearer(token))
    assert resp.status_code == 200
    weekly = {t["user_id"]: t for t in (await _get(api, token, "/api/v2/sales-review/weekly", window="last_week"))["targets"]}
    assert (weekly[str(ae)]["target"], weekly[str(ae)]["per"], weekly[str(sdr)]["target"]) == (4, "week", 3) and weekly[str(ae)]["count"] == 0
    monthly = {t["user_id"]: t for t in (await _get(api, token, "/api/v2/sales-review/monthly"))["targets"]}
    assert (monthly[str(ae)]["target"], monthly[str(ae)]["per"], monthly[str(sdr)]["target"]) == (16, "month", 10)
    assert (await _get(api, token, "/api/v2/sales-review/weekly"))["window"]["kind"] == "last_7_days"  # the first time
    assert (await api.put("/api/v2/sales-review/weekly/window", json={"kind": "last_week"}, headers=bearer(token))).json() == {"kind": "last_week"}
    assert (await _get(api, token, "/api/v2/sales-review/weekly"))["window"]["kind"] == "last_week"
    assert (await _get(api, token_for(head, "sales_head"), "/api/v2/sales-review/weekly"))["window"]["kind"] == "last_7_days"  # John's own choice, not Rakesh's
    assert (await api.put("/api/v2/sales-review/weekly/window", json={"kind": "bogus"}, headers=bearer(token))).json() == {"kind": "last_week"}  # an unknown window changes nothing


async def test_email_replies_are_counted_apart_from_conversations_in_the_analytics_activity(api, db_session):
    admin, _, ae, _, _ = await _world(db_session)
    body = await _get(api, token_for(admin, "ceo"), "/api/v2/analytics/activity")
    assert all("email_replies" in rep for rep in [*body["sdrs"], *body["aes"], *body["others"]])
