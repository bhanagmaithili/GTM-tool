"""The new analytics: outcomes and win rate, cohort conversion, deals at risk with reasons, what changed, and the forecast."""
from __future__ import annotations

from datetime import date, timedelta

from gtm.modules.analytics.forecast import bounds
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_user, token_for


async def _move(db_session, deal, from_stage, to_stage, at):
    await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage=from_stage, to_stage=to_stage, changed_at=at)


async def _world(db_session):
    now = utc_now_naive()
    ae = await make_user(db_session, role="ae", name="Ada AE")
    account = await make_account(db_session, name="Analytics Co")
    ago = lambda days: now - timedelta(days=days)  # noqa: E731
    # Won 3 days ago, 40 days after it was created; it skipped POC on the way.
    won = await make_deal(db_session, account, name="Won deal", stage="closed_won", value=90000, source="outbound", assigned_to_id=ae, created_at=ago(43))
    await _move(db_session, won, "demo_scheduled", "qualified_lead", ago(30))
    await _move(db_session, won, "qualified_lead", "closed_won", ago(3))
    # Lost after being qualified: a loss.
    lost = await make_deal(db_session, account, name="Lost deal", stage="not_a_fit", value=40000, source="inbound", assigned_to_id=ae, created_at=ago(20))
    await _move(db_session, lost, "demo_done", "qualified_lead", ago(10))
    await _move(db_session, lost, "qualified_lead", "not_a_fit", ago(2))
    # Not a fit straight after the demo: disqualified, not lost.
    dq = await make_deal(db_session, account, name="Disqualified deal", stage="not_a_fit", value=10000, source="inbound", created_at=ago(9))
    await _move(db_session, dq, "demo_scheduled", "not_a_fit", ago(1))
    # Parked: never in win rate.
    await make_deal(db_session, account, name="Parked deal", stage="on_hold", created_at=ago(5))
    # Open, quiet, stuck, date passed, pushed twice.
    stuck = await make_deal(
        db_session, account, name="Stuck deal", stage="qualified_lead", value=120000, assigned_to_id=ae, created_at=ago(6),
        stage_entered_at=ago(60), close_date_est=(now - timedelta(days=4)).date(),
    )  # fmt: skip
    await _move(db_session, stuck, "demo_done", "qualified_lead", ago(5))
    for before, after in (("2026-10-01", "2026-10-20"), ("2026-10-20", "2026-11-05")):
        await add_activity(db_session, type="field_change", deal_id=stuck, source="system", content=f"close_date_est: {before} → {after}", created_at=ago(2))
    await add_activity(db_session, type="field_change", deal_id=stuck, source="system", content="value: 100000 → 120000", created_at=ago(2))
    return token_for(ae), {"ae": ae, "account": account, "won": won, "lost": lost, "dq": dq, "stuck": stuck}


async def test_outcomes_count_wins_losses_and_cycle_by_explicit_rules(api, db_session):
    token, _ = await _world(db_session)

    body = (await api.get("/api/v2/analytics/outcomes", params={"window_days": 30}, headers=bearer(token))).json()

    period = body["period"]
    assert (period["won"], period["won_value"], period["lost"], period["lost_value"], period["disqualified"]) == (1, 90000.0, 1, 40000.0, 1)
    assert period["win_rate"] == {"hits": 1, "of": 2, "pct": 50.0}
    assert (period["win_rate_by_value"], period["cycle_median_days"], period["average_won_value"]) == (69.2, 40.0, 90000.0)
    assert period["created"] == 4  # the won deal was created 43 days ago
    assert body["previous"]["won"] == 0
    sources = {row["label"]: row for row in body["by_source"]}
    assert (sources["Outbound"]["won"], sources["Inbound"]["lost"], sources["Inbound"]["win_rate"]["of"]) == (1, 1, 1)
    assert {row["label"] for row in body["by_owner"]} >= {"Ada AE"}
    assert "Closed Lost" in body["lost_stages"] or "CLOSED LOST" in [s.upper() for s in body["lost_stages"]]


async def test_cohorts_follow_deals_and_count_skipped_stages_as_passed(api, db_session):
    token, ids = await _world(db_session)

    body = (await api.get("/api/v2/analytics/cohorts", params={"months": 3}, headers=bearer(token))).json()

    assert body["steps"][-1] == "closed_won" and len(body["cohorts"]) == 3
    total = body["total"]
    reached = {step["key"]: step["reached"] for step in total["steps"]}
    # The won deal skipped POC but still counts through every step to Won.
    assert reached["closed_won"] == 1 and reached["poc_done"] >= 1 and reached["qualified_lead"] == 3
    assert (total["lost"], total["disqualified"]) == (1, 1)
    assert any(e["stage"] == "not_a_fit" for e in body["exits"])


async def test_risks_name_the_rule_behind_every_flag(api, db_session):
    token, ids = await _world(db_session)
    recycled = await make_deal(db_session, ids["account"], name="Recycled lead", stage="reprospect", assigned_to_id=ids["ae"])

    body = (await api.get("/api/v2/analytics/risks", headers=bearer(token))).json()

    stuck = next(deal for deal in body["deals"] if deal["id"] == str(ids["stuck"]))
    # Qualified, with a date of meeting but no real close date, which is what counts from Qualified on.
    assert {reason["code"] for reason in stuck["reasons"]} >= {"stuck", "no_close_date", "quiet", "pushed"}
    assert stuck["pushes"] == 2
    counts = {count["code"]: count["deals"] for count in body["counts"]}
    assert counts["pushed"] == 1 and counts["stuck"] >= 1
    # A lead being re-worked has no meeting yet, so a missing date isn't a risk; going quiet still is.
    lead = next(deal for deal in body["deals"] if deal["id"] == str(recycled))
    assert {reason["code"] for reason in lead["reasons"]} == {"quiet"}


async def test_movement_lists_what_changed_in_the_period(api, db_session):
    token, ids = await _world(db_session)

    body = (await api.get("/api/v2/analytics/movement", params={"window_days": 7}, headers=bearer(token))).json()

    buckets = {bucket["key"]: bucket for bucket in body["buckets"]}
    assert [item["id"] for item in buckets["won"]["items"]] == [str(ids["won"])]
    assert [item["id"] for item in buckets["lost"]["items"]] == [str(ids["lost"])]
    assert str(ids["stuck"]) in [item["id"] for item in buckets["slipped"]["items"]]
    assert buckets["increased"]["value"] == 20000.0
    assert str(ids["stuck"]) in [item["id"] for item in buckets["advanced"]["items"]]
    assert buckets["created"]["deals"] == 2  # parked and stuck; the rest are older than a week


def test_forecast_periods_are_calendar_weeks_months_and_quarters():
    today = date(2026, 11, 18)  # a Wednesday

    assert bounds("week", 0, today) == (date(2026, 11, 16), date(2026, 11, 23))
    assert bounds("month", 1, today) == (date(2026, 12, 1), date(2027, 1, 1))
    assert bounds("quarter", 0, today) == (date(2026, 10, 1), date(2027, 1, 1))
    assert bounds("quarter", -1, today) == (date(2026, 7, 1), date(2026, 10, 1))
    assert bounds("all", 0, today) is None


async def test_forecast_rolls_up_wins_and_open_deals_by_their_real_close_date(api, db_session):
    token, ids = await _world(db_session)
    today = utc_now_naive().date()
    start, end = bounds("quarter", 0, today)
    closing = await make_deal(db_session, ids["account"], name="Closing deal", stage="poc_wip", value=50000, assigned_to_id=ids["ae"], close_date=today, commit_to_deal=True)
    await make_deal(db_session, ids["account"], name="Next quarter deal", stage="poc_done", value=30000, assigned_to_id=ids["ae"], close_date=end)
    late = await make_deal(db_session, ids["account"], name="Late deal", stage="commercial_negotiation", value=7000, assigned_to_id=ids["ae"], close_date=today - timedelta(days=1))

    body = (await api.get("/api/v2/analytics/forecast", params={"period": "quarter"}, headers=bearer(token))).json()

    in_quarter = {deal["id"] for deal in body["deals"]}
    assert str(closing) in in_quarter and "Next quarter deal" not in {deal["name"] for deal in body["deals"]}
    assert (body["committed"]["deals"], body["committed"]["value"]) == (1, 50000.0)
    # No MEDDPICC evidence yet, so everything is plain pipeline.
    categories = {bucket["key"]: bucket for bucket in body["categories"]}
    assert categories["commit"]["deals"] == 0 and categories["pipeline"]["value"] == sum(d["value"] for d in body["deals"])
    won_this_quarter = start <= (utc_now_naive() - timedelta(days=3)).date()
    assert body["won"]["value"] == (90000.0 if won_this_quarter else 0.0)
    assert [deal["id"] for deal in body["won_deals"]] == ([str(ids["won"])] if won_this_quarter else [])
    ada = next(row for row in body["by_owner"] if row["label"] == "Ada AE")
    assert ada["value"] == sum(row["value"] for row in body["by_stage"])  # one AE: by stage and by AE add up
    assert str(late) in {deal["id"] for deal in body["overdue"]}
    # The stuck deal is qualified but has no real close date (only a date of meeting).
    assert str(ids["stuck"]) in {deal["id"] for deal in body["undated"]}
