"""Marketing briefs and the content calendar (M2, item 7): a brief from the gap list shows on the calendar, becomes one task, and only Marketing roles and admins see any of it."""
from __future__ import annotations

from sqlalchemy import text

from tests.gtm.factories import bearer, make_user, token_for

BRIEFS, CALENDAR, ASSETS = "/api/v2/marketing/briefs", "/api/v2/marketing/calendar", "/api/v2/marketing/assets"
WINDOW = "?start=2026-12-01&end=2026-12-31"


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    return user, token_for(user, role)


async def test_a_gap_list_brief_shows_on_the_calendar_with_its_asset(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    made = await api.post(BRIEFS, json={"title": "Big Book landing page", "due_on": "2026-12-10", "source": "gap_list", "source_ref": "Motion A: no page for Big Book", "asset_kind": "page", "goal": "Be found", "program": "A"}, headers=bearer(mkt))
    assert made.status_code == 201
    brief = made.json()
    assert brief["asset_id"] and brief["asset_title"] == "Big Book landing page" and brief["source"] == "gap_list"

    cal = (await api.get(CALENDAR + WINDOW, headers=bearer(mkt))).json()
    assert [(i["kind"], i["on"], i["title"], i["brief_id"]) for i in cal["items"]] == [("planned_asset", "2026-12-10", "Big Book landing page", brief["id"])]
    assert cal["items"][0]["asset_id"] == brief["asset_id"] and cal["undated"] == 0
    assert (await api.get(f"{CALENDAR}?start=2026-11-01&end=2026-11-30", headers=bearer(mkt))).json()["items"] == []  # outside the window


async def test_calendar_lists_plain_briefs_posted_assets_once_and_counts_undated(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    await api.post(BRIEFS, json={"title": "Idea with no date", "status": "idea"}, headers=bearer(mkt))
    await api.post(BRIEFS, json={"title": "Plain brief", "due_on": "2026-12-05"}, headers=bearer(mkt))
    dropped = (await api.post(BRIEFS, json={"title": "Dropped", "due_on": "2026-12-06"}, headers=bearer(mkt))).json()
    await api.patch(f"{BRIEFS}/{dropped['id']}", json={"status": "dropped"}, headers=bearer(mkt))
    live = (await api.post(BRIEFS, json={"title": "Q4 post", "due_on": "2026-12-08", "asset_kind": "post"}, headers=bearer(mkt))).json()
    await api.patch(f"{ASSETS}/{live['asset_id']}", json={"status": "posted", "posted_at": "2026-12-09T10:00:00Z", "url": "https://beacon.li/blog/q4"}, headers=bearer(mkt))
    loose = (await api.post(ASSETS, json={"title": "Old post", "kind": "post", "status": "posted", "posted_at": "2026-12-02T09:00:00Z"}, headers=bearer(mkt))).json()

    cal = (await api.get(CALENDAR + WINDOW, headers=bearer(mkt))).json()
    assert [(i["kind"], i["on"]) for i in cal["items"]] == [("posted_asset", "2026-12-02"), ("brief", "2026-12-05"), ("posted_asset", "2026-12-09")]
    assert cal["items"][0]["asset_id"] == loose["id"] and cal["items"][2]["url"] == "https://beacon.li/blog/q4"  # the posted asset stands in for its brief
    assert cal["undated"] == 1
    assert (await api.get(f"{CALENDAR}?start=2026-12-31&end=2026-12-01", headers=bearer(mkt))).status_code == 422


async def test_a_brief_becomes_one_marketing_task(api, db_session):
    user, mkt = await _who(db_session, "marketing")
    brief = (await api.post(BRIEFS, json={"title": "Write the Q4 post", "due_on": "2026-12-10", "program": "A", "channel": "linkedin", "goal": "Reach buyers"}, headers=bearer(mkt))).json()
    task = await api.post(f"{BRIEFS}/{brief['id']}/task", headers=bearer(mkt))
    assert task.status_code == 201
    row = (await db_session.execute(text("select title, workspace, program, channel, assigned_to_id, due_at::date::text as due from tasks where id = :id"), {"id": task.json()["task_id"]})).one()
    assert (row.title, row.workspace, row.program, row.channel, row.assigned_to_id, row.due) == ("Write the Q4 post", "marketing", "A", "linkedin", user, "2026-12-10")
    assert (await api.post(f"{BRIEFS}/{brief['id']}/task", headers=bearer(mkt))).status_code == 409
    assert (await api.get(f"{BRIEFS}/{brief['id']}", headers=bearer(mkt))).json()["task_id"] == task.json()["task_id"]


async def test_brief_validation_and_changes(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    assert (await api.post(BRIEFS, json={"title": "X", "asset_kind": "nonsense"}, headers=bearer(mkt))).status_code == 422
    assert (await api.post(BRIEFS, json={"title": "X", "asset_id": "00000000-0000-0000-0000-000000000001"}, headers=bearer(mkt))).status_code == 404
    assert (await api.post(BRIEFS, json={"title": "X", "status": "weird"}, headers=bearer(mkt))).status_code == 422
    brief = (await api.post(BRIEFS, json={"title": "A", "goal": "g", "due_on": "2026-12-01"}, headers=bearer(mkt))).json()
    changed = (await api.patch(f"{BRIEFS}/{brief['id']}", json={"goal": None, "status": "in_progress", "due_on": None, "title": " New  title "}, headers=bearer(mkt))).json()
    assert (changed["goal"], changed["status"], changed["due_on"], changed["title"]) == (None, "in_progress", None, "New title")
    assert [b["id"] for b in (await api.get(f"{BRIEFS}?status=in_progress", headers=bearer(mkt))).json()["items"]] == [brief["id"]]
    assert (await api.get(f"{BRIEFS}/00000000-0000-0000-0000-000000000001", headers=bearer(mkt))).status_code == 404


async def test_only_marketing_roles_and_admins_reach_briefs_and_the_calendar(api, db_session):
    _, admin = await _who(db_session, "admin")
    _, head = await _who(db_session, "marketing_head")
    brief = (await api.post(BRIEFS, json={"title": "Admin brief", "due_on": "2026-12-03"}, headers=bearer(admin))).json()
    assert (await api.get(CALENDAR + WINDOW, headers=bearer(head))).status_code == 200
    for role in ("sdr", "ae", "finance"):
        _, token = await _who(db_session, role)
        got = [
            await api.get(BRIEFS, headers=bearer(token)), await api.get(f"{BRIEFS}/{brief['id']}", headers=bearer(token)), await api.get(CALENDAR + WINDOW, headers=bearer(token)),
            await api.post(BRIEFS, json={"title": "No"}, headers=bearer(token)), await api.patch(f"{BRIEFS}/{brief['id']}", json={"title": "No"}, headers=bearer(token)),
            await api.post(f"{BRIEFS}/{brief['id']}/task", headers=bearer(token)),
        ]
        assert [r.status_code for r in got] == [403] * 6, role
    assert (await api.get(BRIEFS)).status_code == 401


# ---- campaigns -----------------------------------------------------------------------------------------------------------------------------------------

CAMPAIGNS = "/api/v2/marketing/campaigns"


async def test_a_campaign_holds_a_goal_a_cap_and_a_tracked_link_and_ties_to_briefs_and_assets(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    made = await api.post(CAMPAIGNS, json={"name": "Big Book launch", "goal": "200 downloads", "budget_cap": "5000.50", "currency": "gbp", "starts_on": "2026-12-01", "ends_on": "2026-12-31",
                                           "landing_url": "https://beacon.li/big-book?ref=x", "utm_source": "LinkedIn", "utm_medium": "Paid Social"}, headers=bearer(mkt))
    assert made.status_code == 201
    camp = made.json()
    assert camp["campaign_key"] == "big-book-launch" and camp["currency"] == "GBP" and camp["budget_cap"] == "5000.50" and (camp["briefs"], camp["assets"]) == (0, 0)
    assert (await api.post(CAMPAIGNS, json={"name": "Other", "campaign_key": "Big Book Launch"}, headers=bearer(mkt))).status_code == 409

    link = (await api.post(f"{CAMPAIGNS}/{camp['id']}/tracked-link", headers=bearer(mkt))).json()
    assert link["link"] == "https://beacon.li/big-book?ref=x&utm_source=linkedin&utm_medium=paid-social&utm_campaign=big-book-launch"
    assert (await api.post(f"{CAMPAIGNS}/{camp['id']}/tracked-link", headers=bearer(mkt))).json()["link"] == link["link"]  # asking twice gives the same link

    brief = (await api.post(BRIEFS, json={"title": "Big Book page", "campaign_id": camp["id"], "asset_kind": "page", "due_on": "2026-12-05"}, headers=bearer(mkt))).json()
    assert brief["campaign_id"] == camp["id"]
    asset = (await api.get(f"{ASSETS}/{brief['asset_id']}", headers=bearer(mkt))).json()
    assert asset["campaign_id"] == camp["id"] and asset["campaign"] == "big-book-launch"  # a tracked link on the asset then carries the campaign
    loose = (await api.post(ASSETS, json={"title": "Reddit post", "kind": "post", "campaign_id": camp["id"]}, headers=bearer(mkt))).json()
    assert loose["campaign"] == "big-book-launch"
    assert (await api.get(f"{CAMPAIGNS}/{camp['id']}", headers=bearer(mkt))).json()["briefs"] == 1
    assert (await api.get(f"{CAMPAIGNS}/{camp['id']}", headers=bearer(mkt))).json()["assets"] == 2
    assert [c["id"] for c in (await api.get(CAMPAIGNS, headers=bearer(mkt))).json()["items"]] == [camp["id"]]


async def test_campaign_validation_and_changes(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    assert (await api.post(CAMPAIGNS, json={"name": "X", "starts_on": "2026-12-05", "ends_on": "2026-12-01"}, headers=bearer(mkt))).status_code == 422
    assert (await api.post(CAMPAIGNS, json={"name": "X", "landing_url": "javascript:alert(1)"}, headers=bearer(mkt))).status_code == 422
    assert (await api.post(CAMPAIGNS, json={"name": "X", "budget_cap": "-1"}, headers=bearer(mkt))).status_code == 422
    assert (await api.post(BRIEFS, json={"title": "X", "campaign_id": "00000000-0000-0000-0000-000000000001"}, headers=bearer(mkt))).status_code == 404
    assert (await api.post(ASSETS, json={"title": "X", "kind": "post", "campaign_id": "00000000-0000-0000-0000-000000000001"}, headers=bearer(mkt))).status_code == 404
    camp = (await api.post(CAMPAIGNS, json={"name": "Q4", "goal": "g", "budget_cap": "100"}, headers=bearer(mkt))).json()
    assert (await api.post(f"{CAMPAIGNS}/{camp['id']}/tracked-link", headers=bearer(mkt))).json()["link"] is None
    changed = (await api.patch(f"{CAMPAIGNS}/{camp['id']}", json={"goal": None, "budget_cap": None, "status": "active", "name": " Q4  push "}, headers=bearer(mkt))).json()
    assert (changed["goal"], changed["budget_cap"], changed["status"], changed["name"], changed["campaign_key"]) == (None, None, "active", "Q4 push", "q4")
    assert (await api.get(f"{CAMPAIGNS}/00000000-0000-0000-0000-000000000001", headers=bearer(mkt))).status_code == 404


async def test_only_marketing_roles_and_admins_reach_campaigns(api, db_session):
    _, admin = await _who(db_session, "admin")
    camp = (await api.post(CAMPAIGNS, json={"name": "Admin campaign"}, headers=bearer(admin))).json()
    for role in ("sdr", "ae", "finance"):
        _, token = await _who(db_session, role)
        got = [
            await api.get(CAMPAIGNS, headers=bearer(token)), await api.get(f"{CAMPAIGNS}/{camp['id']}", headers=bearer(token)), await api.post(CAMPAIGNS, json={"name": "No"}, headers=bearer(token)),
            await api.patch(f"{CAMPAIGNS}/{camp['id']}", json={"name": "No"}, headers=bearer(token)), await api.post(f"{CAMPAIGNS}/{camp['id']}/tracked-link", headers=bearer(token)),
        ]
        assert [r.status_code for r in got] == [403] * 5, role
    assert (await api.get(CAMPAIGNS)).status_code == 401
