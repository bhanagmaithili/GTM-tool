"""Sourcing to won on the analytics page: one count per rule, and reps see only their own numbers."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import text

from gtm.modules.analytics.sourcing_view import agent_label
from gtm.modules.analytics.vocabulary import IMPORT_DAY
from gtm.modules.reports import mail
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

RECENT = timedelta(hours=3)


async def _team(db_session):
    tag = uuid.uuid4().hex[:6]
    admin = await make_user(db_session, role="admin", name="Head", email=f"head.{tag}@beacon.li")
    sdr = await make_user(db_session, role="sdr", name="Sam SDR", email=f"sam.{tag}@beacon.li")
    ae = await make_user(db_session, role="ae", name="Ada AE", email=f"ada.{tag}@beacon.li")
    quiet = await make_user(db_session, role="sdr", name="Quiet SDR", email=f"quiet.{tag}@beacon.li")
    for user, role in ((sdr, "sdr"), (ae, "ae"), (quiet, "sdr")):
        await _on_plan(db_session, user, role)
    return {"admin": admin, "sdr": sdr, "ae": ae, "quiet": quiet, "tag": tag, "sam": f"sam.{tag}@beacon.li"}


async def _on_plan(db_session, user, role):
    await db_session.execute(text("INSERT INTO sales_plan_people (user_id, plan_role, active, updated_at) VALUES (:u, :r, true, now())"), {"u": user, "r": role})


async def _get(api, token, path, **params):
    response = await api.get(f"/api/v2/analytics/{path}", headers=bearer(token), params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _email(db_session, **columns):
    return await add_activity(db_session, type="email", medium="email", created_at=utc_now_naive() - RECENT, **columns)


async def test_imported_history_counts_in_nobodys_emails(db_session):
    """M4's rows keep their event under another key, so their opens and bounces read as sends until they're left out."""
    team = await _team(db_session)
    account = await make_account(db_session, name="History Co", sdr_id=team["sdr"])
    person = await make_prospect(db_session, account, sdr_id=team["sdr"], email=f"lead.{team['tag']}@history.example")
    # Instantly writes the lead's address as email_to, which maps the send to the prospect (gtm.modules.mailboxes.privacy).
    live = dict(source="instantly", external_source="instantly", contact_id=person, email_from=team["sam"], email_to=f"lead.{team['tag']}@history.example")
    await _email(db_session, **live, email_message_id="live-1", metadata={"event_type": "email_sent"})
    imported = dict(source="instantly", external_source="instantly_history", contact_id=person)
    await _email(db_session, **imported, email_from=team["sam"], email_message_id="m4-1", metadata={"event": "sent"})
    await _email(db_session, **imported, metadata={"event": "opened"})
    await _email(db_session, **imported, metadata={"event": "bounced"})

    now = utc_now_naive()
    counts = await mail.counts(db_session, now - timedelta(days=1), now)

    assert counts[team["sdr"]].sent == 1 and None not in counts


async def test_funnel_counts_each_account_once_and_each_step_by_its_own_rule(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    now = utc_now_naive()
    account = await make_account(db_session, name="Funnel Co", sdr_id=team["sdr"], assigned_to_id=team["ae"])
    person = await make_prospect(db_session, account, sdr_id=team["sdr"], assigned_to_id=team["ae"], email="buyer@funnelco.example")
    other = await make_prospect(db_session, account, sdr_id=team["sdr"], email="second@funnelco.example")
    # Two people at one account: one account reached. One call connects, and one person emails back.
    call = dict(type="call", medium="call", source="manual", created_by_id=team["sdr"], created_at=now - RECENT)
    await add_activity(db_session, **call, contact_id=person, call_outcome="attempted")
    await add_activity(db_session, **call, contact_id=other, call_outcome="connected")
    await _email(db_session, source="personal_email_sync", contact_id=person, email_from="buyer@funnelco.example", email_to=team["sam"], email_message_id="in-1", created_by_id=team["sdr"])
    # The deals sit at an account of their own: touches at an account where a deal is being worked are not outreach (20 Nov).
    deal_account = await make_account(db_session, name="Funnel Deal Co", sdr_id=team["sdr"], assigned_to_id=team["ae"])
    deal = await make_deal(db_session, deal_account, stage="demo_done", assigned_to_id=team["ae"], sdr_id=team["sdr"])
    second = await make_deal(db_session, deal_account, name="Second deal", stage="demo_scheduled", assigned_to_id=team["ae"], sdr_id=team["sdr"])
    for moved, stage in ((deal, "demo_scheduled"), (deal, "demo_done"), (second, "demo_scheduled")):
        await insert_row(db_session, "deal_stage_history", deal_id=moved, from_stage=None, to_stage=stage, changed_at=now - RECENT)

    body = await _get(api, token, "funnel", window_days=7)

    steps = {step["key"]: step for step in body["steps"]}
    assert (steps["reached"]["count"], steps["responded"]["count"]) == (1, 1)
    assert (steps["meeting"]["count"], steps["demo_done"]["count"]) == (1, 1)  # two deals, one account
    assert (body["people"]["reached"], body["people"]["responded"]) == (2, 2)
    assert steps["reached"]["trust"] == "solid" and steps["responded"]["trust"] == "partial" and steps["sourced"]["trust"] == "new"
    assert steps["meeting"]["now"] == "1 deal in Discovery or Demo scheduled"
    rows = {row["name"]: row for row in body["by_rep"]}
    # By person: people for Reached and Responded (the Activity tab's numbers), deals for the rest, as the lists behind their numbers hold.
    assert (rows["Sam SDR"]["reached"], rows["Sam SDR"]["responded"], rows["Sam SDR"]["meeting"]) == (2, 2, 2)
    # The AE didn't reach anyone but owns the deals; the quiet SDR still has a row.
    assert (rows["Ada AE"]["reached"], rows["Ada AE"]["meeting"]) == (0, 2)
    assert rows["Quiet SDR"]["reached"] == 0
    # With a rep picked, the page is theirs: no team sourcing row, no "sitting with someone".
    picked = await _get(api, token, "funnel", window_days=7, rep_id=str(team["quiet"]))
    assert {step["key"]: step["count"] for step in picked["steps"]}["reached"] == 0
    assert "sourced" not in {step["key"] for step in picked["steps"]} and picked["attention"] == []


async def test_activity_gives_everyone_on_the_plan_a_row_and_names_who_is_gone(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    now = utc_now_naive()
    gone = await make_user(db_session, role="ae", name="Left Long Ago", email=f"gone.{team['tag']}@beacon.li", is_active=False)
    selling = await make_user(db_session, role="admin", name="Also Sells", email=f"sells.{team['tag']}@beacon.li")
    account = await make_account(db_session, name="Activity Co", sdr_id=team["sdr"], assigned_to_id=team["ae"])
    person = await make_prospect(db_session, account, sdr_id=team["sdr"], email="p@activity.example")
    owned = await make_prospect(db_session, account, assigned_to_id=team["ae"], email="o@activity.example")
    call = dict(type="call", medium="call", source="manual", created_at=now - RECENT, contact_id=person)
    await add_activity(db_session, **call, created_by_id=team["sdr"], call_outcome="connected")
    gone_person = await make_prospect(db_session, await make_account(db_session, name="Gone Co", sdr_id=gone), email="g@gone.example")
    await add_activity(db_session, **{**call, "contact_id": gone_person}, created_by_id=gone, call_outcome="attempted")
    sells_person = await make_prospect(db_session, await make_account(db_session, name="Sells Co", sdr_id=selling), email="s@sells.example")
    await add_activity(db_session, **{**call, "contact_id": sells_person}, created_by_id=selling, call_outcome="attempted")
    # A call on a deal past the demo is the AE working it, not prospecting.
    late = await make_deal(db_session, await make_account(db_session, name="Late Co"), name="Late", stage="poc_wip", assigned_to_id=team["ae"])
    await add_activity(db_session, **call, created_by_id=team["sdr"], call_outcome="attempted", deal_id=late)
    # A call on a deal past the demo is the AE working it, not prospecting.
    late = await make_deal(db_session, await make_account(db_session, name="Late Co"), name="Late", stage="poc_wip", assigned_to_id=team["ae"])
    await add_activity(db_session, **call, created_by_id=team["sdr"], call_outcome="attempted", deal_id=late)
    await add_activity(db_session, type="linkedin", source="manual", created_at=now - RECENT, contact_id=person, created_by_id=team["sdr"], content="Accepted the invite")
    # An old LinkedIn log with nobody on it is the person's owner's.
    await add_activity(db_session, type="linkedin", source="manual", created_at=now - RECENT, contact_id=owned)
    await _email(db_session, source="instantly", external_source="instantly", contact_id=person, email_from=f"sipra.{team['tag']}@beaconli.com", email_to="p@activity.example", email_message_id="gone-1", metadata={"event_type": "email_sent"})

    body = await _get(api, token, "activity", window_days=7)

    sdrs = {row["name"]: row for row in body["sdrs"]}
    assert (sdrs["Sam SDR"]["calls"], sdrs["Sam SDR"]["connected"], sdrs["Sam SDR"]["linkedin"], sdrs["Sam SDR"]["accepted"], sdrs["Sam SDR"]["responded"]) == (1, 1, 1, 0, 1)  # the words in a rep's log no longer make an Accepted: only Watchtower's link does (D1, R4.3)
    assert sdrs["Quiet SDR"]["calls"] == 0
    assert next(row for row in body["aes"] if row["name"] == "Ada AE")["linkedin"] == 1
    assert "Also Sells" in {row["name"] for row in body["others"]}
    assert "Left Long Ago" not in {row["name"] for row in [*body["sdrs"], *body["aes"], *body["others"]]}
    assert (body["no_rep"]["calls"], body["no_rep"]["emails"]) == (1, 0)  # the one who left; the unowned send is Unassigned
    assert body["no_rep"]["unassigned_emails"] == 1 and body["no_rep"]["unassigned_calls"] == 0


async def test_deals_splits_pipeline_by_how_real_it_is_and_leaves_tests_out(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    account = await make_account(db_session, name="Pipeline Co")
    kw = dict(assigned_to_id=team["ae"])
    await make_deal(db_session, account, name="Real", stage="qualified_lead", value=100000, **kw)
    await make_deal(db_session, account, name="Demo", stage="demo_done", value=20000, **kw)
    await make_deal(db_session, account, name="Lead", stage="reprospect", value=450000, **kw)
    await make_deal(db_session, account, name="No amount", stage="demo_scheduled", **kw)
    await make_deal(db_session, account, name="[TEST] Simulation", stage="qualified_lead", value=999999, **kw)

    body = await _get(api, token, "deals", window_days=7, rep_id=str(team["ae"]))

    assert (body["qualified"]["deals"], body["qualified"]["value"]) == (1, 100000)
    assert (body["demo"]["deals"], body["demo"]["value"], body["demo"]["no_value"]) == (2, 20000, 1)
    assert (body["early"]["deals"], body["early"]["value"]) == (1, 450000)
    assert [deal["name"] for deal in body["top"]] == ["Real"]
    assert body["by_ae"][0]["qualified_value"] == 100000


async def test_a_win_dates_from_its_close_date_and_the_import_day_says_nothing(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    now = utc_now_naive()
    account = await make_account(db_session, name="Won Co")
    # Moved to won this week but really closed in spring: not this week's win.
    logged_late = await make_deal(db_session, account, name="Logged late", stage="closed_won", value=50000, close_date=date(2026, 3, 1), assigned_to_id=team["ae"])
    await insert_row(db_session, "deal_stage_history", deal_id=logged_late, from_stage="demo_done", to_stage="closed_won", changed_at=now - RECENT)
    # Won this week, with nothing set by hand: the move dates it.
    fresh = await make_deal(db_session, account, name="Fresh", stage="closed_won", value=70000, assigned_to_id=team["ae"])
    await insert_row(db_session, "deal_stage_history", deal_id=fresh, from_stage="demo_done", to_stage="closed_won", changed_at=now - RECENT)
    await db_session.execute(text("UPDATE deals SET created_at = :at WHERE id = :id"), {"at": now - timedelta(days=4), "id": fresh})
    # An imported deal won this week: a win, but its created date says nothing about how long it took.
    imported = await make_deal(db_session, account, name="Imported", stage="closed_won", value=30000, assigned_to_id=team["ae"])
    await insert_row(db_session, "deal_stage_history", deal_id=imported, from_stage="demo_done", to_stage="closed_won", changed_at=now - RECENT)
    await db_session.execute(text("UPDATE deals SET created_at = :at WHERE id = :id"), {"at": datetime.combine(IMPORT_DAY, datetime.min.time()), "id": imported})

    body = await _get(api, token, "outcomes", window_days=7, rep_id=str(team["ae"]))
    assert body["period"]["won"] == 2 and body["period"]["won_value"] == 100000
    assert round(body["period"]["cycle_median_days"]) == 4
    cohorts = await _get(api, token, "cohorts", window_days=7, months=12, rep_id=str(team["ae"]))
    assert sum(row["deals"] for row in cohorts["cohorts"] if row["month"] == IMPORT_DAY.strftime("%Y-%m")) == 0
    # Logged after it closed: it says nothing about the month it was typed in.
    assert sum(row["deals"] for row in cohorts["cohorts"]) == 1


async def test_risk_uses_the_close_date_from_qualified_on_and_the_next_meeting_before(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    today = utc_now_naive().date()
    account = await make_account(db_session, name="Risk Co")
    kw = dict(assigned_to_id=team["ae"])
    # The meeting happened, the real close date is ahead: nothing's wrong with its dates.
    fine = await make_deal(db_session, account, name="Fine", stage="commercial_negotiation", close_date_est=today - timedelta(days=30), close_date=today + timedelta(days=30), **kw)
    late = await make_deal(db_session, account, name="Late", stage="qualified_lead", close_date=today - timedelta(days=3), **kw)
    undated = await make_deal(db_session, account, name="Undated", stage="qualified_lead", **kw)
    demo = await make_deal(db_session, account, name="Demo", stage="demo_done", close_date_est=today - timedelta(days=5), **kw)

    body = await _get(api, token, "risks", window_days=7, rep_id=str(team["ae"]))

    codes = {deal["id"]: {reason["code"] for reason in deal["reasons"]} for deal in body["deals"]}
    assert not codes.get(str(fine), set()) & {"overdue", "no_close_date", "no_next_meeting"}
    assert "overdue" in codes[str(late)] and "no_close_date" in codes[str(undated)]
    assert "no_next_meeting" in codes[str(demo)]
    forecast = await _get(api, token, "forecast", window_days=7, period="all", rep_id=str(team["ae"]))
    assert {deal["id"] for deal in forecast["overdue"]} == {str(late)}


async def test_reps_get_their_own_numbers_and_not_the_teams(api, db_session):
    team = await _team(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Mine Co", sdr_id=team["sdr"], assigned_to_id=team["ae"])
    person = await make_prospect(db_session, account, sdr_id=team["sdr"], assigned_to_id=team["ae"], email="mine@mineco.example", prospect_status="pending_review")
    await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=team["sdr"], contact_id=person, call_outcome="connected", created_at=now - RECENT)
    await make_deal(db_session, await make_account(db_session, name="Mine Deal Co", sdr_id=team["sdr"], assigned_to_id=team["ae"]), name="Mine", stage="demo_done", assigned_to_id=team["ae"], sdr_id=team["sdr"])

    token = token_for(team["sdr"], role="sdr")
    for path in ("funnel", "sourcing", "accounts", "prospecting", "activity", "deals"):
        response = await api.get(f"/api/v2/analytics/{path}", headers=bearer(token))
        assert response.status_code == 403, path

    body = await _get(api, token, "mine", window_days=7)
    assert body["role"] == "sdr" and (body["activity"]["calls"], body["activity"]["reached"]) == (1, 1)
    assert {item["key"]: item["count"] for item in body["waiting"]}["people"] == 1
    assert [row["id"] for row in body["deals"]] == ["demo_done"] and body["attainment"] is None
    # An AE isn't asked to review the people an SDR looks after, and sees their own deals.
    other = await _get(api, token_for(team["ae"], role="ae"), "mine", window_days=7)
    assert "people" not in {item["key"] for item in other["waiting"]} and [row["id"] for row in other["deals"]] == ["demo_done"]
    assert "assigned" not in {step["key"] for step in other["steps"]}
    assert other["activity"]["calls"] == 0


async def test_an_account_set_aside_before_research_is_not_research_and_nothing_set_aside_is_approved(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    now = utc_now_naive()
    row = dict(section="sales", motion="M1", company_name="S", created_at=now - RECENT, updated_at=now - RECENT, is_test=False)
    tag = uuid.uuid4().hex[:6]
    before = await _get(api, token, "sourcing", window_days=7)
    await insert_row(db_session, "sourcing_accounts", **row, domain=f"a{tag}.example", status="pending_review", verdict="Target")
    await insert_row(db_session, "sourcing_accounts", **row, domain=f"b{tag}.example", status="rework_requested", verdict="Target")
    await insert_row(db_session, "sourcing_accounts", **row, domain=f"c{tag}.example", status="approved", verdict="Target")
    await insert_row(db_session, "sourcing_accounts", **row, domain=f"d{tag}.example", status="ignored", verdict="Non-target")
    await insert_row(db_session, "sourcing_accounts", **row, domain=f"e{tag}.example", status="ignored", verdict=None)

    source = await _get(api, token, "sourcing", window_days=7)
    moved = {key: source["tiles"][key] - before["tiles"][key] for key in source["tiles"]}
    assert moved == {"waiting": 2, "agency": 0, "approved": 1, "set_aside": 2, "researched": 4, "set_aside_unresearched": 1, "test_left_out": 0}
    motion = next(line for line in source["motions"] if line["motion"] == "M1")
    assert motion["researched"] == motion["waiting"] + motion["agency"] + motion["approved"]

    funnel = await _get(api, token, "funnel", window_days=7)
    line = next(item for item in funnel["attention"] if item["key"] == "sourced")
    assert f"{source['tiles']['approved']} approved, {source['tiles']['set_aside']} set aside" in line["text"]
    assert next(step for step in funnel["steps"] if step["key"] == "sourced")["count"] == source["tiles"]["researched"]


def test_an_agent_with_no_name_of_its_own_still_reads_like_a_name():
    assert agent_label("prospecting.fix") == "Prospecting fixes"
    assert agent_label("partner.research") == "Partner research"
    assert agent_label("new_agent") == "New agent"


async def test_sourcing_prospecting_and_accounts_read_what_is_there(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    now = utc_now_naive()
    account = await make_account(db_session, name="Book Co", sdr_id=team["sdr"], assigned_to_id=team["ae"], account_status="in_progress")
    await make_account(db_session, name="Parked Co", sdr_id=team["sdr"], account_status="not_a_fit")
    await make_account(db_session, name="Empty Co", sdr_id=team["sdr"])
    await make_prospect(db_session, account, sdr_id=team["sdr"], assigned_to_id=team["ae"], email="a@book.example", email_status="valid", prospect_status="pending_review")
    row = dict(section="sales", motion="M1", domain="s.example", company_name="S", created_at=now - RECENT, updated_at=now - RECENT, status="pending_review", verdict="Target", is_test=False)
    await insert_row(db_session, "sourcing_accounts", **row)
    await insert_row(db_session, "sourcing_accounts", **{**row, "domain": "t.example", "is_test": True})

    source = await _get(api, token, "sourcing", window_days=7)
    assert source["tiles"]["waiting"] >= 1 and source["tiles"]["test_left_out"] >= 1
    motion = next(line for line in source["motions"] if line["motion"] == "M1")
    assert motion["target"] >= 1 and motion["researched"] == motion["target"] + motion["needs"] + motion["non"] + motion["none"]

    books = await _get(api, token, "accounts", rep_id=str(team["sdr"]))
    sam = next(line for line in books["sdrs"] if line["name"] == "Sam SDR")
    assert (sam["n"], sam["parked"], sam["no_people"]) == (3, 1, 1)

    people = await _get(api, token, "prospecting", rep_id=str(team["sdr"]))
    assert (people["total"]["n"], people["total"]["verified"], people["total"]["waiting"]) == (1, 1, 1)


async def test_unassigned_touches_are_listed_and_the_list_is_the_count(api, db_session):
    team = await _team(db_session)
    token = token_for(team["admin"], role="admin")
    now = utc_now_naive()
    owned = await make_account(db_session, name="Owned Co", sdr_id=team["sdr"], assigned_to_id=team["ae"])
    orphan = await make_account(db_session, name="Orphan Co")
    held = await make_prospect(db_session, owned, email="held@owned.example")
    lost = await make_prospect(db_session, orphan, first_name="Lost", email="lost@orphan.example")
    stray = await make_prospect(db_session, None, first_name="Stray", email="stray@nowhere.example")
    call = dict(type="call", medium="call", source="manual", created_at=now - RECENT, created_by_id=team["sdr"], call_outcome="attempted")
    await add_activity(db_session, **call, contact_id=held)
    await add_activity(db_session, **call, contact_id=lost)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="manual", created_at=now - RECENT, created_by_id=team["sdr"], contact_id=stray, content="Hi")
    await db_session.commit()

    activity = await _get(api, token, "activity", window_days=7)
    nobody = activity["no_rep"]
    assert (nobody["unassigned_calls"], nobody["unassigned_emails"], nobody["unassigned_linkedin"]) == (1, 0, 1)
    listed = await _get(api, token, "activity/unassigned-rows", window_days=7)
    assert listed["all_total"] == nobody["unassigned_calls"] + nobody["unassigned_emails"] + nobody["unassigned_linkedin"] == 2
    by_person = {row["person"]: row for row in listed["items"]}
    assert set(by_person) == {"Lost Lee", "Stray Lee"}  # the owned account's call is Sam's, not here
    assert "Nobody owns the account" in by_person["Lost Lee"]["why"] and "made by Sam SDR" in by_person["Lost Lee"]["why"]
    assert "No account on the person" in by_person["Stray Lee"]["why"]
    sdrs = {row["name"]: row for row in activity["sdrs"]}
    assert sdrs["Sam SDR"]["calls"] == 1 and sdrs["Sam SDR"]["linkedin"] == 0
    only_calls = await _get(api, token, "activity/unassigned-rows", window_days=7, channel="call")
    assert only_calls["total"] == 1 and only_calls["all_total"] == 2

    forbidden = await api.get("/api/v2/analytics/activity/unassigned-rows", headers=bearer(token_for(team["sdr"], role="sdr")), params={"window_days": 7})
    assert forbidden.status_code == 403
