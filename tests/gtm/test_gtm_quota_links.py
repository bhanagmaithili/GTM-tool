"""Every figure on the Quota tab opens a list of exactly what it counts (Rakesh, 12 Nov).

For each link the card's number, the Meetings or Deals page it opens and the ids behind them must agree.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_sales_plan import ALL_CHECKS, _earlier_this_month, _meeting, _on_plan

PERIODS = ("month", "quarter")


async def _world(api, db):
    admin = token_for(await make_user(db, role="admin"), "admin")
    ae, other_ae = await make_user(db, role="ae", name="Ada"), await make_user(db, role="ae", name="Other AE")
    sdr = await make_user(db, role="sdr", name="Sam")
    await _on_plan(api, admin, (ae, "ae", "2025-01-01"), (other_ae, "ae", "2025-01-01"), (sdr, "sdr", "2025-01-01"))

    async def account(name, domain, ae_id=ae, sdr_id=sdr, **deal):
        a = await make_account(db, name=name, domain=domain, assigned_to_id=ae_id, sdr_id=sdr_id)
        return a, await make_deal(db, a, name=f"{name} - Beacon", assigned_to_id=ae_id, sdr_id=sdr_id, **deal)

    ids = {}
    for key, (name, domain, ae_id, sdr_id) in {
        "qualified": ("Qualified Co", "qualified.example", ae, sdr), "own": ("Own Co", "own.example", ae, None), "waiting": ("Waiting Co", "waiting.example", ae, sdr),
        "declined": ("Declined Co", "declined.example", ae, sdr), "other": ("Other Co", "other.example", other_ae, None),
    }.items():
        a, d = await account(name, domain, ae_id, sdr_id)
        ids[key] = await _meeting(db, a, d, title=f"{name} first call")
    marketing, md = await account("Lead Co", "lead.example")
    await db.execute(text("UPDATE deals SET is_marketing_lead = true WHERE id = :d"), {"d": md})
    ids["marketing"] = await _meeting(db, marketing, md, title="Lead Co first call")
    await db.commit()
    await db.execute(text("UPDATE companies SET motion = 'M1' WHERE id = (SELECT company_id FROM meetings WHERE id = :m)"), {"m": ids["waiting"]})  # a waiting meeting at an M1 account: two points pending
    await db.commit()
    ae_token = bearer(token_for(ae, "ae"))
    for key, outcome in (("qualified", "qualified"), ("own", "qualified"), ("declined", "not_qualified")):
        body = {"outcome": outcome, "motion": "M1" if outcome == "qualified" else None, "checks": ALL_CHECKS}
        assert (await api.put(f"/api/v2/plan/meetings/{ids[key]}", json=body, headers=ae_token)).status_code == 200
    return admin, ae, other_ae, sdr, ids


async def _page(api, path, who, **params):
    response = await api.get(path, params=params, headers=bearer(who))
    assert response.status_code == 200, response.text
    return response.json()


async def _meetings(api, who, kind, user, period):
    body = await _page(api, "/api/v2/meetings", who, view="past", scope="team", plan=kind, plan_user=str(user), plan_period=period, limit=100)
    return body["total"], {item["id"] for item in body["items"]}


async def test_the_meetings_behind_every_sdr_and_ae_figure_are_the_meetings_the_figure_counts(api, db_session):
    admin, ae, _, sdr, ids = await _world(api, db_session)
    held_roi = await _meeting(db_session, (await db_session.execute(text("SELECT company_id FROM meetings WHERE id = :m"), {"m": ids["qualified"]})).scalar(), None,
                              at=_earlier_this_month(), title="Numbers review", meeting_type="roi_review")
    await db_session.commit()
    for period in PERIODS:
        sdr_card = (await _page(api, f"/api/v2/plan/people/{sdr}", admin, period=period))["sdr"]
        counted = [m for m in sdr_card["meetings"] if m["counted"]]
        total, listed = await _meetings(api, admin, "counted", sdr, period)
        assert (total, listed) == (len(counted), {m["meeting_id"] for m in counted}) and total == 1
        assert sum(m["points"] for m in counted) == (sdr_card["points"] if period == "month" else sdr_card["quarter_points"])
        assert next(m for m in sdr_card["activity"] if m["key"] == "qualified_meetings")["value"] == total
        pending, pending_ids = await _meetings(api, admin, "pending", sdr, period)
        assert pending_ids == {m["meeting_id"] for m in sdr_card["meetings"] if m["status"] == "waiting" and not m["inbound"]} and pending == 1
        assert pending == (sdr_card["pending_meetings"] if period == "month" else sdr_card["quarter_pending_meetings"])  # the top figure is the list's count
        # The points figure for the period is the sum the opened page reports, so "N meetings, P points" reads as the same thing.
        body = await _page(api, "/api/v2/meetings", admin, view="past", scope="team", plan="pending", plan_user=str(sdr), plan_period=period, limit=100)
        assert body["plan_points"] == (sdr_card["pending_points"] if period == "month" else sdr_card["quarter_pending_points"]) == 2
        counted_body = await _page(api, "/api/v2/meetings", admin, view="past", scope="team", plan="counted", plan_user=str(sdr), plan_period=period, limit=100)
        assert counted_body["plan_points"] == (sdr_card["points"] if period == "month" else sdr_card["quarter_points"]) == 2
        assert (await _page(api, "/api/v2/meetings", admin, view="past", scope="team", plan="qualified", plan_user=str(ae), plan_period=period))["plan_points"] is None

        ae_card = (await _page(api, f"/api/v2/plan/people/{ae}", admin, period=period))["ae"]
        measure = {m["key"]: m for m in ae_card["activity"]}
        qualified, qualified_ids = await _meetings(api, admin, "qualified", ae, period)
        assert qualified == measure["qualified_first_meetings"]["value"] == 2 and qualified_ids == {ids["qualified"], ids["own"]}
        own, own_ids = await _meetings(api, admin, "self_sourced", ae, period)
        assert own == measure["self_sourced"]["value"] == 1 and own_ids == {ids["own"]}
        marked, marked_ids = await _meetings(api, admin, "marked", ae, period)
        assert marked_ids == {ids["qualified"], ids["own"], ids["declined"]} and marked == 3
        waiting, waiting_ids = await _meetings(api, admin, "waiting", ae, period)
        assert waiting_ids == {m["meeting_id"] for m in ae_card["waiting"]} == {ids["waiting"], ids["marketing"]} and waiting == 2
        roi, roi_ids = await _meetings(api, admin, "roi_review", ae, period)
        assert roi == measure["roi_reviews"]["value"] == 1 and roi_ids == {held_roi}
        held, held_ids = await _meetings(api, admin, "held", ae, period)
        assert held == len(held_ids) >= 5 and held_roi in held_ids and {m["id"] for m in ae_card["held"]} <= held_ids

    everyone, everyone_ids = await _meetings(api, admin, "waiting_all", ae, "month")
    team = await _page(api, "/api/v2/plan/team", admin)
    assert everyone_ids == {m["meeting_id"] for m in team["waiting"]} and everyone == 3
    no_sdr, no_sdr_ids = await _meetings(api, admin, "waiting_no_sdr", ae, "month")
    assert no_sdr_ids == {m["meeting_id"] for m in team["waiting"] if m["sdr"] is None and not m["inbound"]} and no_sdr == 1


async def test_the_deals_behind_every_ae_figure_are_the_deals_the_figure_counts(api, db_session):
    admin, ae, other_ae, _, _ = await _world(api, db_session)
    today = date.today()
    account = await make_account(db_session, name="Deals Co", domain="deals.example", assigned_to_id=ae)

    async def deal(name, owner=ae, **columns):
        return str(await make_deal(db_session, account, name=name, assigned_to_id=owner, currency_code="USD", **columns))

    won = await deal("Won with money", stage="closed_won", value=90000, close_date=today)
    bare = await deal("Won with nothing", stage="closed_won", close_date=today)
    await deal("CEO closed", stage="closed_won", value=50000, close_date=today, founder_role="closed")
    await deal("Someone else's win", owner=other_ae, stage="closed_won", value=10000, close_date=today)
    from gtm.modules.plan.calendar import next_quarter, quarter_of

    this_q, next_q = quarter_of(today, 4)[1], next_quarter(today, 4)[1]
    open_qualified = await deal("Open qualified", stage="poc_wip", value=200000, close_date=this_q.end)
    entered = await deal("Entered this month", stage="qualified_lead", value=60000, close_date=next_q.start)
    later = await deal("Closes later", stage="poc_wip", value=70000, close_date=next_q.end + timedelta(days=40))
    undated = await deal("No close date", stage="poc_wip", value=80000)
    passed = await deal("Date passed", stage="poc_wip", value=90000, close_date=this_q.start - timedelta(days=10))
    await insert_row(db_session, "deal_stage_history", deal_id=entered, to_stage="qualified_lead", changed_at=_earlier_this_month())
    await db_session.commit()

    async def deals(kind, period):
        body = await _page(api, "/api/v2/deals", admin, plan=kind, plan_user=str(ae), plan_period=period)
        return {card["id"] for column in body["columns"] for card in column["deals"]} if "columns" in body else {card["id"] for card in body["items"]}

    for period in PERIODS:
        card = (await _page(api, f"/api/v2/plan/people/{ae}", admin, period=period))["ae"]
        assert await deals("won", period) == {d["id"] for d in card["quarter_won"]} == {won, bare}
        assert round(sum(d["acv_usd"] for d in card["quarter_won"])) == card["quarter_booked"] == 90000
        assert await deals("won_no_amount", period) == {bare} and card["won_without_amount"] == 1
        assert await deals("open_qualified", period) == {open_qualified, entered, later, undated, passed}  # every open qualified deal, whatever its date
        # By close date: this quarter, next quarter, later, no close date, already passed: each list is its figure, and only the two quarters count.
        buckets = {b["key"]: b for b in card["pipeline_buckets"]}
        for key, expected in (("this", {open_qualified}), ("next", {entered}), ("later", {later}), ("unscheduled", {undated}), ("past", {passed})):
            assert await deals(f"pipeline_{key}", period) == expected and buckets[key]["deals"] == len(expected), key
        assert (buckets["this"]["amount"], buckets["next"]["amount"], buckets["later"]["amount"], buckets["unscheduled"]["amount"], buckets["past"]["amount"]) == (200000, 60000, 70000, 80000, 90000)
        assert card["open_pipeline"] == 60000 and card["still_to_close"] == card["quarter_quota"] - 90000
        assert await deals("new_qualified", period) == {entered}
        assert next(m for m in card["pipeline"] if m["key"] == "new_qualified")["value"] == 60000


async def test_someone_elses_figures_and_the_teams_queue_are_only_for_those_who_see_every_scorecard(api, db_session):
    admin, ae, other_ae, sdr, _ = await _world(api, db_session)
    mine = bearer(token_for(ae, "ae"))
    own = await api.get("/api/v2/meetings", params={"view": "past", "scope": "team", "plan": "waiting", "plan_user": str(ae)}, headers=mine)
    assert own.status_code == 200 and own.json()["total"] == 2
    for kind, user in (("waiting", other_ae), ("counted", sdr), ("waiting_all", ae), ("waiting_no_sdr", ae)):
        denied = await api.get("/api/v2/meetings", params={"view": "past", "scope": "team", "plan": kind, "plan_user": str(user)}, headers=mine)
        assert denied.status_code == 403, kind
    assert (await api.get("/api/v2/deals", params={"plan": "won", "plan_user": str(other_ae)}, headers=mine)).status_code == 403
    assert (await api.get("/api/v2/deals", params={"plan": "won"}, headers=mine)).status_code == 200  # no plan_user: their own
    assert (await api.get("/api/v2/meetings", params={"plan": "nonsense"}, headers=bearer(admin))).status_code == 422


async def test_a_list_says_how_many_of_its_figure_a_viewer_cannot_see_instead_of_coming_up_short(api, db_session):
    admin, ae, _, sdr, ids = await _world(api, db_session)
    # A held first meeting from someone else's calendar whose attendees are nobody the account's people or domain: the viewer is not in it
    # and it is not clearly the account's, so the Meetings list leaves it out (mailbox privacy) while the figure counts it.
    account = await make_account(db_session, name="Private Co", domain="privateco.example", assigned_to_id=ae, sdr_id=sdr)
    deal = await make_deal(db_session, account, name="Private Co - Beacon", assigned_to_id=ae, sdr_id=sdr)
    private = await _meeting(db_session, account, deal, title="Private Co first call", external_source="google_calendar", owner_user_id=ae,
                             attendees=[{"email": "stranger@elsewhere.example"}])  # fmt: skip
    await db_session.execute(text("UPDATE meetings SET attendees = CAST(:a AS jsonb) WHERE id = :m"), {"a": '[{"email": "stranger@elsewhere.example"}]', "m": private})
    await db_session.commit()
    card = (await _page(api, "/api/v2/plan/team", admin, period="month"))
    figure = len(card["waiting"])
    body = await _page(api, "/api/v2/meetings", admin, view="past", scope="team", plan="waiting_all", plan_period="month", limit=100)
    assert body["plan_total"] == figure and body["total"] == figure - 1 and body["plan_private"] == 1  # "N of M shown, K private"
    assert private not in {item["id"] for item in body["items"]}
    mine = await _page(api, "/api/v2/meetings", token_for(ae, "ae"), view="past", scope="team", plan="waiting", plan_user=str(ae), limit=100)
    assert private in {item["id"] for item in mine["items"]} and mine["plan_private"] == 0  # the AE is the calendar's owner: they see it
    # A held meeting dated later today is not "not yet past": the Past view holds anything with an outcome.
    later = await _meeting(db_session, (await db_session.execute(text("SELECT company_id FROM meetings WHERE id = :m"), {"m": ids["waiting"]})).scalar(), None, title="Held, dated ahead")
    await db_session.execute(text("UPDATE meetings SET scheduled_at = now() AT TIME ZONE 'utc' + interval '1 hour' WHERE id = :m"), {"m": later})
    await db_session.commit()
    after = await _page(api, "/api/v2/meetings", admin, view="past", scope="team", plan="waiting_all", plan_period="month", limit=100)
    assert after["plan_total"] == after["total"] + after["plan_private"]


async def test_a_partnerships_meeting_is_neither_in_the_sales_figure_nor_missing_from_its_list(api, db_session):
    """Production (12 Nov): two held first meetings were in the 'waiting on an AE's call' figure but never on the Meetings page, because
    they belong to the Partnerships workspace and the page lists one workspace. The sales plan counts the workspace it is read in."""
    admin, ae, _, sdr, ids = await _world(api, db_session)
    account = await make_account(db_session, name="Partner Co", domain="partnerco.example", assigned_to_id=ae)
    partner = await _meeting(db_session, account, None, title="Partner Co first call")
    await db_session.execute(text("UPDATE meetings SET workspace = 'partner' WHERE id = :m"), {"m": partner})
    await db_session.commit()
    team = await _page(api, "/api/v2/plan/team", admin, period="month")
    body = await _page(api, "/api/v2/meetings", admin, view="past", scope="team", plan="waiting_all", plan_period="month", limit=100)
    assert partner not in {m["meeting_id"] for m in team["waiting"]}
    assert body["total"] == body["plan_total"] == len(team["waiting"])
    for kind in ("waiting", "qualified"):
        mine = await _page(api, "/api/v2/meetings", token_for(ae, "ae"), view="past", scope="team", plan=kind, plan_user=str(ae), limit=100)
        assert partner not in {item["id"] for item in mine["items"]} and mine["total"] == mine["plan_total"]


async def test_a_partnerships_deal_changes_no_sales_quota_figure_and_is_in_no_quota_list(api, db_session):
    """Rakesh, 12 Nov: sales quota counts the Sales workspace only."""
    admin, ae, _, sdr, ids = await _world(api, db_session)
    today = date.today()
    account = await make_account(db_session, name="Partner Deals Co", domain="partnerdeals.example", assigned_to_id=ae)

    async def deal(name, **columns):
        return str(await make_deal(db_session, account, name=name, assigned_to_id=ae, currency_code="USD", **columns))

    sales_win = await deal("Sales win", stage="closed_won", value=40000, close_date=today)
    partner_win = await deal("Partner win", stage="closed_won", value=70000, close_date=today)
    partner_open = await deal("Partner open", stage="poc_wip", value=90000)
    partner_new = await deal("Partner new", stage="qualified_lead", value=30000)
    await insert_row(db_session, "deal_stage_history", deal_id=partner_new, to_stage="qualified_lead", changed_at=_earlier_this_month())
    for deal_id in (partner_win, partner_open, partner_new):
        await db_session.execute(text("UPDATE deals SET workspace = 'partner' WHERE id = :d"), {"d": deal_id})
    await db_session.commit()

    for period in PERIODS:
        card = (await _page(api, f"/api/v2/plan/people/{ae}", admin, period=period))["ae"]
        assert card["quarter_booked"] == 40000 and {d["id"] for d in card["quarter_won"]} == {sales_win}
        assert card["open_pipeline"] == 0
        assert next(m for m in card["pipeline"] if m["key"] == "new_qualified")["value"] == 0
        for kind in ("won", "open_qualified", "new_qualified", "pipeline_this", "pipeline_next", "pipeline_unscheduled"):
            listed = await _page(api, "/api/v2/deals", admin, plan=kind, plan_user=str(ae), plan_period=period)
            found = {c["id"] for column in listed.get("columns", []) for c in column["deals"]} if "columns" in listed else {c["id"] for c in listed["items"]}
            assert not found & {partner_win, partner_open, partner_new}, kind
        won = await _page(api, "/api/v2/deals", admin, plan="won", plan_user=str(ae), plan_period=period)
        assert {c["id"] for column in won.get("columns", []) for c in column["deals"]} == {sales_win} if "columns" in won else {c["id"] for c in won["items"]} == {sales_win}


async def test_a_waiting_meeting_at_an_account_with_no_motion_still_counts_as_one_waiting_and_zero_points(api, db_session):
    """CloudPay (12 Nov): the card said 0 waiting because the account had no motion yet, while the list under it showed the meeting."""
    admin, _, _, sdr, ids = await _world(api, db_session)
    await db_session.execute(text("UPDATE companies SET motion = NULL WHERE id = (SELECT company_id FROM meetings WHERE id = :m)"), {"m": ids["waiting"]})
    await db_session.commit()
    for period in PERIODS:
        card = (await _page(api, f"/api/v2/plan/people/{sdr}", admin, period=period))["sdr"]
        total, _ = await _meetings(api, admin, "pending", sdr, period)
        assert total == 1 and card["pending_meetings" if period == "month" else "quarter_pending_meetings"] == 1
        assert card["pending_points" if period == "month" else "quarter_pending_points"] == 0  # points follow once the AE picks the motion
        touches = next(m for m in card["activity"] if m["key"] == "touches")
        assert "WhatsApp" in touches["help"] and "WhatsApp" not in touches["label"]
