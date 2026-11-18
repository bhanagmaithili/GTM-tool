"""Marketing Inbound: the cohort funnel, hand-off against the 24-hour window, channels, the pipeline marketing sourced, and drill-downs."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


async def _milestone(db_session, account, deal, key, at):
    await insert_row(db_session, "company_stage_milestones", company_id=account, deal_id=deal, milestone_key=key, first_reached_at=at, created_at=at, updated_at=at)


async def _world(db_session):
    now = utc_now_naive()
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    ae = await make_user(db_session, role="ae", name="Ada AE")
    # Worked: assigned, touched an hour after it arrived, demo held, won.
    worked = await make_account(db_session, name="MQL Worked", lead_origin="marketing", marketing_channel="google_ads", marketing_added_at=now - timedelta(days=5), sdr_id=sdr)
    person = await make_prospect(db_session, worked, lead_origin="marketing")
    await add_activity(db_session, type="call", contact_id=person, created_at=now - timedelta(days=5) + timedelta(hours=1))
    deal = await make_deal(db_session, worked, value=50000, is_marketing_lead=True)
    await _milestone(db_session, worked, deal, "demo_done", now - timedelta(days=2))
    await _milestone(db_session, worked, deal, "closed_won", now - timedelta(days=1))
    # Assigned two days ago, nobody has touched it: overdue, and the nudge went out.
    late = await make_account(db_session, name="MQL Late", lead_origin="marketing", marketing_channel="events:CS Summit", marketing_added_at=now - timedelta(days=3), assigned_to_id=ae)
    await insert_row(db_session, "marketing_assignment_reminders", company_id=late, user_id=ae, role="ae", assigned_at=now - timedelta(days=2), remind_at=now - timedelta(days=1), status="sent")
    # Nobody owns it yet.
    loose = await make_account(db_session, name="MQL Loose", lead_origin="marketing", marketing_added_at=now - timedelta(days=1))
    # Too old for a 30-day range, and a sales account that never counts.
    await make_account(db_session, name="MQL Old", lead_origin="marketing", marketing_added_at=now - timedelta(days=60))
    await make_account(db_session, name="Sales Only")
    return token_for(sdr), worked, late, loose, deal


async def test_the_summary_follows_each_lead_from_added_to_won(api, db_session):
    token, *_ = await _world(db_session)

    body = (await api.get("/api/v2/marketing/summary", params={"days": 30}, headers=bearer(token))).json()

    assert [(step["key"], step["count"]) for step in body["funnel"]] == [
        ("added", 3), ("assigned", 2), ("touched", 1), ("demo_scheduled", 1), ("demo_done", 1), ("closed_won", 1),
    ]  # fmt: skip
    assert body["funnel"][1]["pct_of_added"] == 66.7
    assert body["pickup"] == {"unassigned": 1, "waiting": 0, "overdue": 1}
    assert (body["pickup_window_hours"], body["hours_to_first_touch"], body["prospects_added"]) == (24, 1.0, 1)
    tiles = {tile["key"]: tile["count"] for tile in body["pipeline"]}
    assert (tiles["demo_done"], tiles["closed_won"], tiles["demo_scheduled"], body["won_value"]) == (1, 1, 0, 50000.0)
    channels = {row["label"]: row for row in body["channels"]}
    assert set(channels) == {"Google Ads", "Event: CS Summit", "Unspecified"}
    assert (channels["Google Ads"]["touched"], channels["Google Ads"]["to_demo_pct"], channels["Unspecified"]["value"]) == (1, 100.0, "")
    everything = (await api.get("/api/v2/marketing/summary", params={"days": 0}, headers=bearer(token))).json()
    assert everything["funnel"][0]["count"] == 4


async def test_queues_and_drill_downs_list_the_leads_behind_a_number(api, db_session):
    token, worked, late, loose, deal = await _world(db_session)

    def names(rows):
        return [row["name"] for row in rows]

    queue = (await api.get("/api/v2/marketing/accounts", params={"missing": "touched"}, headers=bearer(token))).json()
    assert names(queue) == ["MQL Late", "MQL Loose"]  # oldest first
    assert [(row["pickup"], row["nudged"], (row["owner"] or {}).get("name")) for row in queue] == [("overdue", True, "Ada AE"), ("unassigned", False, None)]
    loose_only = (await api.get("/api/v2/marketing/accounts", params={"pickup": "unassigned"}, headers=bearer(token))).json()
    assert names(loose_only) == ["MQL Loose"] and loose_only[0]["pickup"] == "unassigned"  # the list behind the unassigned notice
    assert (await api.get("/api/v2/marketing/accounts", params={"pickup": "overdue"}, headers=bearer(token))).status_code == 422
    no_demo = (await api.get("/api/v2/marketing/accounts", params={"missing": "demo_scheduled"}, headers=bearer(token))).json()
    assert names(no_demo) == ["MQL Late", "MQL Loose"]
    won = (await api.get("/api/v2/marketing/accounts", params={"reached": "closed_won"}, headers=bearer(token))).json()
    assert names(won) == ["MQL Worked"] and won[0]["sdr"]["name"] == "Sam SDR" and won[0]["first_touch_at"]
    unspecified = (await api.get("/api/v2/marketing/accounts", params={"channel": ""}, headers=bearer(token))).json()
    assert names(unspecified) == ["MQL Loose"]

    deals = (await api.get("/api/v2/marketing/deals", params={"milestone": "closed_won"}, headers=bearer(token))).json()
    assert [(row["id"], row["account"]["name"], row["value"], row["sdr"]["name"]) for row in deals] == [(str(deal), "MQL Worked", 50000.0, "Sam SDR")]
    assert (await api.get("/api/v2/marketing/deals", params={"milestone": "nope"}, headers=bearer(token))).status_code == 422
    assert (await api.get("/api/v2/marketing/accounts", params={"reached": "nope"}, headers=bearer(token))).status_code == 422
