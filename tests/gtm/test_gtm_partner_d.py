"""Group D (partnerships end-to-end, 14 Nov 2026): rep tags and the Industry/Designation filters on Partnerships accounts, and a partner rep's My numbers."""
from __future__ import annotations

import uuid

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_partner_accounts import _partner_row, _person

PARTNER = {workspace.HEADER: "partner"}


async def _tag(api, headers, name, shared=False):
    response = await api.post("/api/v2/tags", json={"name": name, "shared": shared}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _names(api, headers, **params):
    response = await api.get("/api/v2/partner-accounts", params={"limit": 200, **params}, headers={**headers, **PARTNER})
    assert response.status_code == 200, response.text
    return sorted(item["name"] for item in response.json()["items"])


async def test_a_tag_made_in_partnerships_is_a_partner_tag_and_sales_never_sees_it(api, db_session):
    _, rep = await _person(db_session, "ae", partner=True)
    sales_tag = await _tag(api, rep, "Warm")  # no header: Sales
    partner_tag = await _tag(api, {**rep, **PARTNER}, "Warm")  # the same name in the other workspace is allowed
    shared_partner = await _tag(api, {**rep, **PARTNER}, "Team push", shared=True)
    assert sales_tag != partner_tag
    assert sorted(t["name"] for t in (await api.get("/api/v2/tags", headers=rep)).json()) == ["Warm"]
    assert sorted(t["id"] for t in (await api.get("/api/v2/tags", headers={**rep, **PARTNER})).json()) == sorted([partner_tag, shared_partner])
    # A Sales tag cannot be put on a record from Partnerships, nor read there.
    assert (await api.post(f"/api/v2/tags/{sales_tag}/apply", json={}, headers={**rep, **PARTNER})).status_code == 404
    assert (await api.post(f"/api/v2/tags/{shared_partner}/apply", json={}, headers=rep)).status_code == 404
    # Another partner user sees the shared one only, and only inside Partnerships.
    _, other = await _person(db_session, "sdr", partner=True)
    assert [t["name"] for t in (await api.get("/api/v2/tags", headers={**other, **PARTNER})).json()] == ["Team push"]
    assert (await api.get("/api/v2/tags", headers=other)).json() == []


async def test_a_partner_account_carries_partner_tags_and_the_list_filters_by_them(api, db_session):
    _, rep = await _person(db_session, "ae", partner=True)
    one = await make_account(db_session, name="Tagged Partner", domain=f"t{uuid.uuid4().hex[:6]}.com")
    two = await make_account(db_session, name="Plain Partner", domain=f"p{uuid.uuid4().hex[:6]}.com")
    for company in (one, two):
        await _partner_row(db_session, company)
    await db_session.commit()
    partner_tag = await _tag(api, {**rep, **PARTNER}, "Hot")
    sales_tag = await _tag(api, rep, "Hot sales")
    assert (await api.post(f"/api/v2/tags/{partner_tag}/apply", json={"account_ids": [str(one)]}, headers={**rep, **PARTNER})).json()["added"] == 1
    assert (await api.post(f"/api/v2/tags/{sales_tag}/apply", json={"account_ids": [str(two)]}, headers=rep)).json()["added"] == 1
    assert await _names(api, rep, tag=partner_tag) == ["Tagged Partner"]
    assert await _names(api, rep, tag=sales_tag) == []  # a Sales tag matches nothing in Partnerships
    on = (await api.post("/api/v2/tags/on", json={"account_ids": [str(one), str(two)]}, headers={**rep, **PARTNER})).json()["accounts"]
    assert [t["name"] for t in on[str(one)]] == ["Hot"] and on[str(two)] == []
    sales_on = (await api.post("/api/v2/tags/on", json={"account_ids": [str(one), str(two)]}, headers=rep)).json()["accounts"]
    assert sales_on[str(one)] == [] and [t["name"] for t in sales_on[str(two)]] == ["Hot sales"]
    # Someone else's private partner tag matches nothing for another partner user.
    _, other = await _person(db_session, "sdr", partner=True)
    assert await _names(api, other, tag=partner_tag) == []


async def test_the_partner_list_filters_by_industry_and_by_what_someone_there_is_called(api, db_session):
    _, rep = await _person(db_session, "ae", partner=True)
    soft = await make_account(db_session, name="Soft Partner", domain=f"s{uuid.uuid4().hex[:6]}.com", industry="Enterprise Software")
    bank = await make_account(db_session, name="Bank Partner", domain=f"b{uuid.uuid4().hex[:6]}.com", industry="Banking")
    sales_only = await make_account(db_session, name="Sales Software", domain=f"x{uuid.uuid4().hex[:6]}.com", industry="Software")
    for company in (soft, bank):
        await _partner_row(db_session, company)
    await make_prospect(db_session, soft, first_name="Vee", title="SVP, Partnerships")
    await make_prospect(db_session, bank, first_name="Eng", title="Software Engineer")
    await make_prospect(db_session, sales_only, first_name="Vip", title="Vice President Sales")
    await db_session.commit()
    assert await _names(api, rep, industry_contains="software") == ["Soft Partner"]  # a sales-only account never appears
    assert await _names(api, rep, industry_contains="Enterprise  software") == ["Soft Partner"]
    assert await _names(api, rep, designation_contains="vice president") == ["Soft Partner"]  # SVP reads as vice president
    assert await _names(api, rep, designation_contains="engineer") == ["Bank Partner"]
    assert await _names(api, rep, industry_contains="software", designation_contains="engineer") == []
    # Sales keeps its own filters: the same words on the Sales list find the Sales account.
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    found = (await api.get("/api/v2/accounts", params={"limit": 200, "origin": "all", "industry_contains": "software"}, headers=admin)).json()["items"]
    assert "Sales Software" in {item["name"] for item in found} and "Bank Partner" not in {item["name"] for item in found}


async def test_a_sales_tag_filter_ignores_partner_tags(api, db_session):
    rep_id = await make_user(db_session, role="ae", name="Sales Tagger")
    rep = bearer(token_for(rep_id, "ae"))
    account = await make_account(db_session, name="Both Co", domain=f"o{uuid.uuid4().hex[:6]}.com", assigned_to_id=rep_id)
    await db_session.commit()
    sales_tag = await _tag(api, rep, "Mine")
    await api.post(f"/api/v2/tags/{sales_tag}/apply", json={"account_ids": [str(account)]}, headers=rep)
    found = (await api.get("/api/v2/accounts", params={"limit": 200, "origin": "all", "tag": sales_tag}, headers=rep)).json()["items"]
    assert [item["name"] for item in found] == ["Both Co"]
    assert (await db_session.execute(text("SELECT workspace FROM rep_tags WHERE id = :id"), {"id": sales_tag})).scalar() == "sales"


# ---- My numbers for a partner rep -------------------------------------------------------------------------------------------------


async def _mine_world(db):
    from datetime import timedelta

    from gtm.platform.types import utc_now_naive
    from tests.gtm.factories import add_activity, insert_row, make_deal

    tag = uuid.uuid4().hex[:6]
    now = utc_now_naive()
    recent = now - timedelta(hours=3)
    me = await make_user(db, role="ae", name="Pat Partner", email=f"pat.{tag}@beacon.li")
    await db.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": me})
    partner_co = await make_account(db, name="Partner Co", domain=f"pc{tag}.com")
    sales_co = await make_account(db, name="Sales Co", domain=f"sc{tag}.com", assigned_to_id=me)
    await _partner_row(db, partner_co, ae=me)
    inside = await make_prospect(db, partner_co, email=f"in.{tag}@partnerco.example")
    outside = await make_prospect(db, sales_co, email=f"out.{tag}@salesco.example", assigned_to_id=me)
    call = dict(type="call", medium="call", source="manual", created_by_id=me, created_at=recent)
    await add_activity(db, **call, contact_id=inside, call_outcome="connected")
    await add_activity(db, **call, contact_id=outside, call_outcome="connected")
    await add_activity(db, **call, contact_id=outside, call_outcome="attempted")
    await add_activity(db, type="note", medium="linkedin", source="manual", created_by_id=me, created_at=recent, contact_id=inside, content="Connection request sent")
    partner_deal = await make_deal(db, partner_co, name="Partner deal", stage="p_first_meeting_scheduled", workspace="partner", assigned_to_id=me)
    # The Sales deal sits at an account of its own: a call at an account where a Sales deal is being worked is not Sales outreach (20 Nov), and this world is about whose calls each page counts.
    await make_deal(db, await make_account(db, name="Sales Deal Co", domain=f"sd{tag}.com", assigned_to_id=me), name="Sales deal", stage="demo_done", assigned_to_id=me)
    await insert_row(db, "deal_stage_history", deal_id=partner_deal, from_stage="p_identified", to_stage="p_first_meeting_done", changed_at=recent)
    await insert_row(db, "meetings", id=uuid.uuid4(), title="Partner call", company_id=partner_co, scheduled_at=recent, status="completed", workspace="partner", owner_user_id=me, is_internal=False, manually_linked=False, created_at=recent, attendees=[])
    await insert_row(db, "meetings", id=uuid.uuid4(), title="Sales call", company_id=sales_co, scheduled_at=recent, status="completed", workspace="sales", owner_user_id=me, is_internal=False, manually_linked=False, created_at=recent, attendees=[])
    await db.commit()
    return me, bearer(token_for(me, "ae"))


async def test_a_partner_reps_numbers_count_only_the_partner_workspace(api, db_session):
    me, headers = await _mine_world(db_session)
    sales = (await api.get("/api/v2/analytics/mine", params={"window_days": 7}, headers=headers)).json()
    mine = (await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers={**headers, **PARTNER})).json()
    # The Sales page counts the calls at Sales accounts, the partner page the one at a partner account: each dashboard its own owners.
    assert sales["activity"]["calls"] == 2
    assert (mine["activity"]["calls"], mine["activity"]["connected"], mine["activity"]["reached"], mine["activity"]["linkedin"]) == (1, 1, 1, 1)
    assert mine["activity"]["meetings_held"] == 1 and mine["activity"]["meetings_booked"] == 1  # the Sales meeting is not counted
    assert mine["role"] == "ae" and mine["accounts"] == 1 and mine["people"] == 1
    # Deals and milestones come from the partner stages, never a Sales stage id.
    assert [(row["stage"], row["label"], row["deals"]) for row in mine["deals"]] == [("p_first_meeting_scheduled", "MEETING SCHEDULED", 1)]
    assert {row["key"]: row["reached"] for row in mine["milestones"]}["first_meeting"] == 1
    assert "targets" not in mine and "attainment" not in mine  # actuals only


async def test_the_partner_page_answers_even_without_the_header_and_only_to_partner_users(api, db_session):
    me, headers = await _mine_world(db_session)
    bare = (await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers=headers)).json()
    assert bare["activity"]["calls"] == 1 and bare["accounts"] == 1  # scoped to Partnerships whatever header came
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    assert (await api.get("/api/v2/analytics/partners/mine", headers=rep)).status_code == 403


async def test_a_partner_reps_waiting_list_is_the_partner_workspaces(api, db_session):
    from datetime import timedelta

    from gtm.platform.types import utc_now_naive
    from tests.gtm.factories import insert_row

    me, headers = await _mine_world(db_session)
    past = utc_now_naive() - timedelta(days=2)
    for workspace_name in ("partner", "sales", "sales"):
        await insert_row(db_session, "tasks", id=uuid.uuid4(), entity_type="account", entity_id=uuid.uuid4(), task_type="follow_up", title="t", status="open", priority="medium", due_at=past, assigned_to_id=me, workspace=workspace_name, created_at=past, updated_at=past)
    await db_session.commit()
    mine = (await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers={**headers, **PARTNER})).json()
    assert {item["key"]: item["count"] for item in mine["waiting"]}["overdue"] == 1  # the two Sales tasks aren't ours


async def test_a_pasted_list_on_the_partner_list_matches_exactly_and_says_which_name_found_nothing(api, db_session):
    _, rep = await _person(db_session, "ae", partner=True)
    coupa = await make_account(db_session, name="Coupa Software, Inc.", domain=f"coupa{uuid.uuid4().hex[:4]}.com")
    docebo = await make_account(db_session, name="Docebo", domain="docebo-test.com")
    await make_account(db_session, name="Docebo Labs", domain=f"dl{uuid.uuid4().hex[:4]}.com")
    sales_only = await make_account(db_session, name="Salesonly Corp", domain=f"so{uuid.uuid4().hex[:4]}.com")
    for company in (coupa, docebo):
        await _partner_row(db_session, company)
    await db_session.commit()
    assert sales_only  # no partner row
    assert await _names(api, rep, q="Coupa Software, docebo-test.com", exact="true") == ["Coupa Software, Inc.", "Docebo"]
    assert await _names(api, rep, q="Docebo, Nothing Co", exact="true") == ["Docebo"]  # exact: not Docebo Labs, which isn't a partner anyway
    assert await _names(api, rep, q="Salesonly Corp, Docebo", exact="true") == ["Docebo"]  # a Sales-only account is never found here
    assert await _names(api, rep, q="Docebo") == ["Docebo"]  # one word is still the plain search
    found = (await api.get("/api/v2/partner-accounts/search-terms", params={"q": "Coupa Software, Nothing Co, Salesonly Corp"}, headers={**rep, **PARTNER})).json()
    assert {row["term"]: row["accounts"] for row in found} == {"Coupa Software": 1, "Nothing Co": 0, "Salesonly Corp": 0}
    assert (await api.get("/api/v2/partner-accounts/search-terms", params={"q": "Docebo"}, headers={**rep, **PARTNER})).json() == []


async def test_the_release_rows_for_partnerships_exist_with_a_partner_note_and_simulations_that_are_files(db_session):
    import json
    from pathlib import Path

    rows = (await db_session.execute(text("SELECT version, notes_by_persona, simulation_ids, simulation_personas FROM release WHERE version IN ('v5.23-ptr-tags','v5.24-ptr-mine','v5.25-ptr-catch')"))).all()
    assert {row.version for row in rows} == {"v5.23-ptr-tags", "v5.24-ptr-mine", "v5.25-ptr-catch"}
    folder = Path(__file__).resolve().parents[2] / "frontend" / "training" / "simulations"
    for row in rows:
        assert set(row.notes_by_persona) == {"partner"} and row.notes_by_persona["partner"]
        assert len(row.version) <= 16
        for simulation in row.simulation_ids:
            made = json.loads((folder / f"{simulation}.json").read_text())
            assert made["personas"] == ["partner"] == row.simulation_personas[simulation] and made["release"] == row.version
    # Nothing in the notes promises a partner target or the things that stay in Sales.
    assert all("Not for Partnerships" in row.notes_by_persona["partner"] for row in rows if row.version == "v5.25-ptr-catch")


async def test_a_partner_reps_numbers_are_not_reduced_by_a_sales_deal_or_a_sales_customer_at_the_same_company(api, db_session):
    from tests.gtm.factories import make_deal

    me, headers = await _mine_world(db_session)
    partner_co = await db_session.scalar(text("SELECT id FROM companies WHERE name = 'Partner Co' ORDER BY created_at DESC LIMIT 1"))
    await make_deal(db_session, partner_co, name="Sales deal at the partner company", stage="demo_done", assigned_to_id=me)
    await make_deal(db_session, partner_co, name="Sales customer", stage="closed_won", assigned_to_id=me)
    await db_session.commit()
    mine = (await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers={**headers, **PARTNER})).json()
    assert (mine["activity"]["calls"], mine["activity"]["connected"], mine["activity"]["reached"], mine["activity"]["linkedin"]) == (1, 1, 1, 1)


async def test_a_partner_deal_at_fit_confirmed_or_later_is_a_deal_not_outreach_and_earlier_ones_still_count(api, db_session):
    me, headers = await _mine_world(db_session)
    # Read first: the Sales page's calls do not follow a partner deal's stage (they are at Sales accounts).
    sales = (await api.get("/api/v2/analytics/mine", params={"window_days": 7}, headers=headers)).json()
    assert sales["activity"]["calls"] == 2

    async def calls():
        return (await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers={**headers, **PARTNER})).json()["activity"]

    # The world's partner deal is at Meeting scheduled: still outreach (the two tests above rest on it).
    assert (await calls())["calls"] == 1
    for stage, counts in (("p_first_meeting_done", 1), ("p_fit_confirmed", 0), ("p_pilot_live", 0), ("p_active", 0), ("p_lost", 1)):
        # A deal is judged by the stage it had when the call was made (its history), so a stage change before the call is recorded as one.
        await db_session.execute(text("UPDATE deals SET stage = :stage WHERE name = 'Partner deal'"), {"stage": stage})
        await db_session.execute(text("DELETE FROM deal_stage_history WHERE deal_id = (SELECT id FROM deals WHERE name = 'Partner deal')"))
        await db_session.execute(text("INSERT INTO deal_stage_history (id, deal_id, from_stage, to_stage, changed_at) SELECT gen_random_uuid(), id, NULL, :stage, now() - interval '2 days' FROM deals WHERE name = 'Partner deal'"), {"stage": stage})
        await db_session.commit()
        assert (await calls())["calls"] == counts, stage


async def test_a_partner_reps_calls_and_responded_open_lists_that_equal_the_page_figures(api, db_session):
    """Partner My numbers' Calls, Emails and Responded open their lists (the same /analytics/mine/activity-rows, under the partner header): each list is its figure, at partner accounts only."""
    me, headers = await _mine_world(db_session)
    partner = {**headers, **PARTNER}
    mine = (await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers=partner)).json()["activity"]
    assert (mine["calls"], mine["connected"], mine["responded"]) == (1, 1, 1)
    path = "/api/v2/analytics/mine/activity-rows"
    for kind, count in (("calls", mine["calls"]), ("emails", mine["emails"]), ("responded", mine["responded"]), ("email_replies", mine["email_replies"]), ("linkedin_replies", mine["linkedin_replies"])):
        body = (await api.get(path, params={"window_days": 7, "kind": kind}, headers=partner)).json()
        assert body["all_total"] == len(body["items"]) == count, kind
    connected = (await api.get(path, params={"window_days": 7, "kind": "calls", "connected": True}, headers=partner)).json()
    assert connected["all_total"] == mine["connected"]
    # The Sales page's own lists are not changed by it: its two calls are at Sales accounts.
    sales = (await api.get(path, params={"window_days": 7, "kind": "calls"}, headers=headers)).json()
    assert sales["all_total"] == 2
