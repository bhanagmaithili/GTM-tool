"""Deals: the pipeline board, its filters and funnel, the deal record, history and timeline."""
from __future__ import annotations

import json
from datetime import date, timedelta

from sqlalchemy import text

from tests.gtm.factories import add_activity, bearer, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for
from gtm.platform.types import utc_now_naive


async def _board(api, token, query=""):
    body = (await api.get(f"/api/v2/deals?tz=UTC{query}", headers=bearer(token))).json()
    return {item["id"]: item for item in body["items"]}, body["summary"]


async def test_close_date_passed_reads_the_real_close_date_on_open_deals(api, db_session):
    token = token_for(await make_user(db_session, role="ae"))
    account = await make_account(db_session, name="Dates Co")
    yesterday = utc_now_naive().date() - timedelta(days=1)
    await make_deal(db_session, account, stage="qualified_lead", close_date_est=yesterday)
    passed = await make_deal(db_session, account, stage="qualified_lead", close_date=yesterday)
    await make_deal(db_session, account, stage="qualified_lead", close_date=yesterday + timedelta(days=30))
    await make_deal(db_session, account, stage="closed_won", close_date=yesterday)

    _, summary = await _board(api, token, f"&account_id={account}")
    items, _ = await _board(api, token, f"&account_id={account}&close_passed=true")

    assert summary["overdue_close"] == 1 and set(items) == {str(passed)}


async def test_the_board_shows_live_deals_and_weighs_the_funnel_per_currency(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Funnel Co")
    demo = await make_deal(db_session, account, stage="demo_done", value=100)
    qualified = await make_deal(db_session, account, stage="qualified_lead", value=1000, currency_code="INR")
    won = await make_deal(db_session, account, stage="closed_won", value=500)
    deleted = await make_deal(db_session, account, deleted_at=utc_now_naive())
    prospect_lane = await make_deal(db_session, account, pipeline_type="prospect", stage="prospecting")

    items, summary = await _board(api, token_for(rep), f"&account_id={account}")

    assert set(items) == {str(demo), str(qualified), str(won)} and str(deleted) not in items and str(prospect_lane) not in items
    buckets = {bucket["key"]: bucket for bucket in summary["buckets"]}
    assert buckets["total"]["count"] == 3 and buckets["active"]["count"] == 2
    assert buckets["tofu"]["weighted"] == [{"currency": "INR", "total": 200.0, "count": 1}]
    assert buckets["bofu"]["weighted"] == [{"currency": "USD", "total": 500.0, "count": 1}]
    assert items[str(qualified)]["currency"] == "INR" and items[str(won)]["stall_threshold_days"] is None


async def test_filters_follow_the_classic_rules(api, db_session):
    rep = await make_user(db_session, role="sdr")
    other = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Harbor Systems")
    person = await make_prospect(db_session, account)
    yesterday = date.today() - timedelta(days=1)
    mine = await make_deal(db_session, account, name="Mine", sdr_id=rep, geography="US", next_step="Send pricing", close_date_est=yesterday)
    theirs = await make_deal(db_session, account, name="Theirs", assigned_to_id=other, marketing_source="events:SaaStr London", is_marketing_lead=True)
    unowned = await make_deal(db_session, account, name="Unowned", geography="APAC", marketing_source="google_ads", close_date_est=date.today() + timedelta(days=3))
    await link_stakeholder(db_session, theirs, person)
    await add_activity(db_session, deal_id=theirs, type="email", email_from="ana@harbor.example", created_at=utc_now_naive() - timedelta(days=1))
    await add_activity(db_session, deal_id=unowned, type="call", source="aircall", created_at=utc_now_naive() - timedelta(days=10))
    token, scope = token_for(rep, "sdr"), f"&account_id={account}"

    async def ids(query):
        return set((await _board(api, token, scope + query))[0])

    assert await ids("&mine=true") == {str(mine)}  # the SDR slot counts as mine
    assert await ids("&owner=__unassigned__") == {str(mine), str(unowned)}
    assert await ids("&geography=America") == {str(mine)}
    assert await ids("&geography=Rest of the World") == {str(unowned)}
    assert await ids("&marketing=__none__") == {str(mine)}
    assert await ids("&marketing=__any__") == {str(theirs), str(unowned)}
    assert await ids("&event=saastr london") == {str(theirs)}
    assert await ids("&close=overdue") == {str(mine)}
    assert await ids("&close=this_week") == {str(unowned)}
    assert await ids("&close=missing") == {str(theirs)}
    assert await ids("&next_step=missing") == {str(theirs), str(unowned)}
    assert await ids("&contacts=has") == {str(theirs)}
    assert await ids("&q=harbor") == {str(mine), str(theirs), str(unowned)}  # the account name matches
    # Needs attention: a client waiting on us, or an overdue next step.
    assert await ids("&needs_attention=true") == {str(theirs)}
    assert await ids("&activity=7d") == {str(unowned)}  # touched 10 days ago; a deal never touched is "none"
    assert await ids("&activity=none") == {str(mine)}


async def test_the_record_carries_meddpicc_evidence_stakeholders_and_the_stage_journey(api, db_session):
    rep = await make_user(db_session, role="ae", name="Ana AE")
    account = await make_account(db_session)
    champion = await make_prospect(db_session, account, first_name="Cam", last_name="Pion", title="Head of PS", persona="technical_evaluator", buying_role="champion")
    entered = utc_now_naive() - timedelta(days=5)
    deal = await make_deal(
        db_session,
        account,
        stage="closed_lost",
        stage_entered_at=entered,
        qualification={
            "meddpicc": {"metrics": 3, "champion": 1},
            "meddpicc_details": {"metrics": {"notes": "Saves 2 FTEs", "updated_at": utc_now_naive().isoformat()}},
            "meddpicc_ai": {"dimensions": {"champion": {"level": 1, "reason": "Named in two calls", "confidence": "low"}}},
            "close_reason": "pricing",
            "close_reason_detail": "Went with a cheaper tool",
        },
    )
    await link_stakeholder(db_session, deal, champion, "champion")
    for frm, to, days, reason in ((None, "demo_done", 30, None), ("demo_done", "closed_lost", 5, "pricing")):
        await db_session.execute(
            text("INSERT INTO deal_stage_history (id, deal_id, from_stage, to_stage, changed_by_id, changed_at, reason, source) "
                 "VALUES (gen_random_uuid(), :d, :f, :t, :u, :at, :r, 'stage_move')"),
            {"d": deal, "f": frm, "t": to, "u": rep, "at": utc_now_naive() - timedelta(days=days), "r": reason},
        )  # fmt: skip

    body = (await api.get(f"/api/v2/deals/{deal}", headers=bearer(token_for(rep)))).json()

    dims = {d["key"]: d for d in body["meddpicc"]["dimensions"]}
    assert dims["metrics"]["flag"] == "green" and dims["metrics"]["notes"] == "Saves 2 FTEs"
    assert dims["champion"]["flag"] == "yellow" and dims["champion"]["ai_reason"] == "Named in two calls"
    assert body["meddpicc"]["forecast_category"] == "pipeline" and "Economic Buyer" in body["meddpicc"]["blockers"]
    assert body["stakeholders"] == [{"id": str(champion), "name": "Cam Pion", "title": "Head of PS", "email": body["stakeholders"][0]["email"], "phone": None, "linkedin_url": None, "persona": "technical_evaluator", "buying_role": "champion", "role": "champion"}]
    assert [v["stage"] for v in body["journey"]] == ["demo_done", "closed_lost"]
    assert body["journey"][0]["left_at"] == body["journey"][1]["entered_at"] and body["journey"][1]["by"]["name"] == "Ana AE"
    assert (body["close_reason"], body["close_reason_detail"]) == ("pricing", "Went with a cheaper tool")


async def test_history_names_who_moved_the_deal_and_why(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    ae = await make_user(db_session, role="ae", name="Sam AE")
    account = await make_account(db_session)
    deal = await make_deal(db_session, account, stage="poc_wip", qualification={"meddpicc": {"metrics": 1}})
    await db_session.execute(text("SELECT set_config('gtm.actor_id', :a, true)"), {"a": str(admin)})
    await db_session.execute(
        text("UPDATE deals SET stage = 'closed_lost', assigned_to_id = :ae, value = 900, "
             "qualification = CAST(:q AS jsonb) WHERE id = :id"),
        {"ae": ae, "id": deal, "q": json.dumps({"meddpicc": {"metrics": 2}, "close_reason": "pricing", "close_reason_detail": "Budget cut"})},
    )  # fmt: skip

    history = (await api.get(f"/api/v2/deals/{deal}/history", headers=bearer(token_for(admin, "admin")))).json()

    moved = next(entry for entry in history if entry["kind"] == "status")
    assert moved["changes"]["stage"] == {"from": "poc_wip", "to": "closed_lost"} and moved["reason"] == "Pricing — Budget cut"
    assert moved["actor"]["name"] == "Ada Admin"
    edit = next(entry for entry in history if entry["kind"] == "changed")
    assert edit["changes"]["assigned_to_id"]["to"] == "Sam AE"
    assert edit["changes"]["MEDDPICC Metrics"] == {"from": "Identified", "to": "Validated"}


async def test_the_deal_timeline_includes_its_stakeholders_touches(api, db_session):
    rep = await make_user(db_session)
    account = await make_account(db_session)
    buyer = await make_prospect(db_session, account)
    bystander = await make_prospect(db_session, account)
    deal = await make_deal(db_session, account)
    await link_stakeholder(db_session, deal, buyer)
    await add_activity(db_session, deal_id=deal, type="email", content="Proposal sent")
    await add_activity(db_session, contact_id=buyer, type="call", content="Discussed timeline")
    await add_activity(db_session, contact_id=bystander, type="call", content="Unrelated")
    await db_session.execute(
        text("INSERT INTO meetings (id, title, deal_id, scheduled_at, manually_linked) VALUES (gen_random_uuid(), 'Demo', :d, now(), false)"),
        {"d": deal},
    )

    page = (await api.get(f"/api/v2/timeline/deals/{deal}", headers=bearer(token_for(rep)))).json()

    bodies = {item["body"] or item["title"] for item in page["items"]}
    assert {"Proposal sent", "Discussed timeline", "Demo"} <= bodies and "Unrelated" not in bodies


async def test_options_use_the_workspace_stages(api, db_session):
    rep = await make_user(db_session)
    stages = [{"id": "open", "label": "OPEN", "group": "active"}, {"id": "demo_done", "label": "5.DEMO DONE", "group": "active", "color": "#1d4ed8"},
              {"id": "closed_won", "label": "12.CLOSED WON", "group": "closed", "color": "#22c55e"}]  # fmt: skip
    await db_session.execute(
        text("INSERT INTO workspace_settings (id, deal_stage_settings) VALUES (1, CAST(:s AS json)) "
             "ON CONFLICT (id) DO UPDATE SET deal_stage_settings = CAST(:s AS json)"),
        {"s": json.dumps(stages)},
    )  # fmt: skip
    account = await make_account(db_session)
    await make_deal(db_session, account, tags=["expansion", "q4"], marketing_source="events:Ortus Club, London")

    body = (await api.get("/api/v2/deals/options", headers=bearer(token_for(rep)))).json()

    assert [(s["id"], s["label"], s["color"]) for s in body["stages"]] == [
        ("reprospect", "OPEN", "gray"), ("demo_done", "DEMO DONE", "blue"), ("closed_won", "CLOSED WON", "green"),
    ]  # fmt: skip
    assert {"expansion", "q4"} <= set(body["tags"]) and "Ortus Club, London" in body["events"]
    rules = {rule["value"]: rule["flags"] for rule in body["stage_rules"]}
    assert rules["closed_lost"]["requires_close_reason"] and rules["qualified_lead"]["gate_identify_pain_validated"]
