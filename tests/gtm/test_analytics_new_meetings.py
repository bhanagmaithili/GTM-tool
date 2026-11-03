"""An AE's New meetings: the Funnel's Meeting booked, credited to the deal's AE, with the same deals on the list behind it.

Meetings counts every meeting with prospects, so a third call with someone already in the pipeline adds to it. New meetings
is for what that hides: how many accounts reached Demo scheduled for the first time in the period.
"""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import text

from app.api.v1.endpoints import analytics
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for

IN_PERIOD = timedelta(hours=3)
BEFORE = timedelta(days=40)


async def _team(db_session):
    tag = uuid.uuid4().hex[:6]
    admin = await make_user(db_session, role="admin", name="Head", email=f"head.{tag}@beacon.li")
    ae = await make_user(db_session, role="ae", name="Ada AE", email=f"ada.{tag}@beacon.li")
    other = await make_user(db_session, role="ae", name="Otto AE", email=f"otto.{tag}@beacon.li")
    for user in (ae, other):
        await db_session.execute(text("INSERT INTO sales_plan_people (user_id, plan_role, active, updated_at) VALUES (:u, 'ae', true, now())"), {"u": user})
    return {"token": token_for(admin, role="admin"), "ae": ae, "other": other}


async def _deal_at(db_session, account, owner, *moved_ago, **columns):
    deal = await make_deal(db_session, account, stage="demo_scheduled", assigned_to_id=owner, **{"name": "Deal", **columns})
    for ago in moved_ago:
        await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="reprospect", to_stage="demo_scheduled", changed_at=utc_now_naive() - ago)
    return deal


async def _meeting(db_session, owner, deal, account, hours_ago):
    when = utc_now_naive() - timedelta(hours=hours_ago)
    await insert_row(
        db_session, "meetings", company_id=account, deal_id=deal, owner_user_id=owner, status="completed", external_source="tldv", is_internal=False, meeting_type="demo",
        manually_linked=False, created_at=when, updated_at=when, title="A call", scheduled_at=when,
    )  # fmt: skip


async def _board(api, token, path="activity", **params):
    response = await api.get(f"/api/v2/analytics/{path}", headers=bearer(token), params={"window_days": 7, **params})
    assert response.status_code == 200, response.text
    return response.json()


def _ae(body, name="Ada AE"):
    return next(row for row in body["aes"] if row["name"] == name)


async def _listed(db_session, rep, *, metric="ae_new_meetings", geography=(), limit=50):
    return await analytics.sales_activity_drilldown(
        db_session, None, metric=metric, window_days=7, rep_id=rep, geography=list(geography), from_date=None, to_date=None, limit=limit, offset=0,
    )  # fmt: skip


async def test_only_an_accounts_first_time_in_the_period_is_new(api, db_session):
    w = await _team(db_session)
    new = await _deal_at(db_session, await make_account(db_session, name="New Co"), w["ae"], IN_PERIOD)
    # Someone already in the pipeline, met twice this week: two meetings, nothing new.
    repeat_account = await make_account(db_session, name="Repeat Co")
    repeat = await _deal_at(db_session, repeat_account, w["ae"], BEFORE)
    await _meeting(db_session, w["ae"], repeat, repeat_account, hours_ago=2)
    await _meeting(db_session, w["ae"], repeat, repeat_account, hours_ago=30)
    # Reached Demo scheduled before the period and came back to it in the period.
    await _deal_at(db_session, await make_account(db_session, name="Back Co"), w["ae"], BEFORE, IN_PERIOD)
    # Outside the period altogether.
    await _deal_at(db_session, await make_account(db_session, name="Old Co"), w["ae"], BEFORE)
    # A second deal on an account a colleague's deal already got to.
    second = await make_account(db_session, name="Second Co")
    await _deal_at(db_session, second, w["other"], BEFORE)
    await _deal_at(db_session, second, w["ae"], IN_PERIOD, name="Second deal")
    # A colleague's new meeting is theirs.
    theirs = await _deal_at(db_session, await make_account(db_session, name="Their Co"), w["other"], IN_PERIOD)

    body = await _board(api, w["token"])

    ada = _ae(body)
    assert (ada["new_meetings"], ada["meetings"]) == (1, 2)
    # What a rep's "moved into the stage" number would have called new: these three deals.
    assert ada["booked"] == 3
    assert _ae(body, "Otto AE")["new_meetings"] == 1
    # Every account the Funnel counts is one AE's new meeting.
    funnel = await _board(api, w["token"], "funnel")
    assert next(step for step in funnel["steps"] if step["key"] == "meeting")["count"] == 2

    assert [row.deal_id for row in (await _listed(db_session, w["ae"])).rows] == [str(new)]
    assert [row.deal_id for row in (await _listed(db_session, w["other"])).rows] == [str(theirs)]
    # Pages on what it counted, not on every move into the stage.
    assert (await _listed(db_session, w["ae"], limit=1)).has_more is False


async def test_a_deleted_or_simulated_deal_says_nothing_about_an_account(api, db_session):
    w = await _team(db_session)
    account = await make_account(db_session, name="Duplicate Co")
    await _deal_at(db_session, account, w["ae"], BEFORE, name="The duplicate", deleted_at=utc_now_naive())
    await _deal_at(db_session, account, w["ae"], BEFORE, name="[TEST] A simulation")
    live = await _deal_at(db_session, account, w["ae"], IN_PERIOD)
    await _deal_at(db_session, await make_account(db_session, name="Sim Co"), w["ae"], IN_PERIOD, name="[TEST] Another simulation")

    assert _ae(await _board(api, w["token"]))["new_meetings"] == 1
    assert [row.deal_id for row in (await _listed(db_session, w["ae"])).rows] == [str(live)]


async def test_a_deal_with_no_account_stands_alone(api, db_session):
    w = await _team(db_session)
    alone = await _deal_at(db_session, None, w["ae"], IN_PERIOD)

    assert _ae(await _board(api, w["token"]))["new_meetings"] == 1
    assert [row.deal_id for row in (await _listed(db_session, w["ae"])).rows] == [str(alone)]


async def test_two_deals_reaching_it_together_credit_one_and_the_list_agrees(api, db_session):
    w = await _team(db_session)
    account = await make_account(db_session, name="Tied Co")
    at = utc_now_naive() - IN_PERIOD
    for owner in (w["ae"], w["other"]):
        deal = await make_deal(db_session, account, stage="demo_scheduled", assigned_to_id=owner)
        await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="reprospect", to_stage="demo_scheduled", changed_at=at)

    body = await _board(api, w["token"])

    numbers = [_ae(body, name)["new_meetings"] for name in ("Ada AE", "Otto AE")]
    lists = [(await _listed(db_session, rep)).returned_count for rep in (w["ae"], w["other"])]
    assert sorted(numbers) == [0, 1] and lists == numbers


async def test_picking_a_rep_or_a_region_leaves_the_number_and_its_list_matching(api, db_session):
    w = await _team(db_session)
    # A colleague's earlier deal still makes this one not new when only Ada is picked.
    shared = await make_account(db_session, name="Shared Co")
    await _deal_at(db_session, shared, w["other"], BEFORE, geography="US")
    await _deal_at(db_session, shared, w["ae"], IN_PERIOD, geography="US")
    america = await _deal_at(db_session, await make_account(db_session, name="US Co"), w["ae"], IN_PERIOD, geography="US")
    india = await _deal_at(db_session, await make_account(db_session, name="India Co"), w["ae"], IN_PERIOD, geography="India")

    picked = await _board(api, w["token"], rep_id=str(w["ae"]))
    assert _ae(picked)["new_meetings"] == 2
    assert {row.deal_id for row in (await _listed(db_session, w["ae"])).rows} == {str(america), str(india)}

    region = await _board(api, w["token"], geography="America")
    assert _ae(region)["new_meetings"] == 1
    assert [row.deal_id for row in (await _listed(db_session, w["ae"], geography=["America"])).rows] == [str(america)]


async def test_an_ae_sees_the_same_number_on_their_own_page_beside_the_booked_target(api, db_session):
    w = await _team(db_session)
    settings = json.dumps({"weekly_targets": {"ae": {"demos_booked": 5}}})
    await db_session.execute(text("INSERT INTO workspace_settings (id, analytics_settings) VALUES (1, CAST(:s AS json)) ON CONFLICT (id) DO UPDATE SET analytics_settings = CAST(:s AS json)"), {"s": settings})
    await _deal_at(db_session, await make_account(db_session, name="New Co"), w["ae"], IN_PERIOD)
    await _deal_at(db_session, await make_account(db_session, name="Back Co"), w["ae"], BEFORE, IN_PERIOD)

    team_row = _ae(await _board(api, w["token"]))
    own = await _board(api, token_for(w["ae"], role="ae"), "mine")

    assert own["activity"]["new_meetings"] == team_row["new_meetings"] == 1
    assert own["targets"]["demos_booked"] == 5
