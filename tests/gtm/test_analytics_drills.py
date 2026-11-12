"""Every count on a rep's own page opens the list of exactly what it counts (Rakesh, 12 Nov).

For each measure the page's number, the Accounts, Prospects or Deals page it opens and its ids must agree; someone else's figures need the
right to see every scorecard.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

RECENT = timedelta(hours=3)
OLD = timedelta(days=60)
PAGES = {"accounts": "/api/v2/accounts", "people": "/api/v2/prospects", "deals": "/api/v2/deals"}


async def _world(db):
    tag = uuid.uuid4().hex[:6]
    admin = await make_user(db, role="admin", name="Head", email=f"head.{tag}@beacon.li")
    sdr = await make_user(db, role="sdr", name="Sam SDR", email=f"sam.{tag}@beacon.li")
    ae = await make_user(db, role="ae", name="Ada AE", email=f"ada.{tag}@beacon.li")
    for user, role in ((sdr, "sdr"), (ae, "ae")):
        await db.execute(text("INSERT INTO sales_plan_people (user_id, plan_role, active, updated_at) VALUES (:u, :r, true, now())"), {"u": user, "r": role})
    now = utc_now_naive()
    first = await make_account(db, name="First Co", sdr_id=sdr, assigned_to_id=ae, sdr_assigned_at=now - RECENT, prospected_at=now - RECENT)
    second = await make_account(db, name="Second Co", sdr_id=sdr, sdr_assigned_at=now - OLD, prospected_at=now - OLD)
    gone = await make_account(db, name="Gone Co", sdr_id=sdr, deleted_at=now)
    people = [await make_prospect(db, first, sdr_id=sdr, assigned_to_id=ae, email=f"p{i}.{tag}@first.example") for i in range(2)]
    other = await make_prospect(db, second, sdr_id=sdr, email=f"q.{tag}@second.example")
    lost = await make_prospect(db, gone, sdr_id=sdr, email=f"r.{tag}@gone.example")
    call = dict(type="call", medium="call", source="manual", created_by_id=sdr, created_at=now - RECENT)
    await add_activity(db, **call, contact_id=people[0], call_outcome="connected")
    await add_activity(db, **call, contact_id=people[1], call_outcome="attempted")
    await add_activity(db, **call, contact_id=other, call_outcome="attempted")
    await add_activity(db, **call, contact_id=lost, call_outcome="connected")
    sent = dict(type="email", medium="email", source="instantly", external_source="instantly", email_from=f"sam.{tag}@beacon.li", created_at=now - RECENT)
    await add_activity(db, **sent, contact_id=people[0], email_to=f"p0.{tag}@first.example", email_message_id="live-1", metadata={"event_type": "email_sent"}, created_by_id=sdr)
    await add_activity(db, type="email", medium="email", source="personal_email_sync", contact_id=other, email_from=f"q.{tag}@second.example", email_to=f"sam.{tag}@beacon.li", email_message_id="in-1", created_by_id=sdr, created_at=now - RECENT)
    deal = await make_deal(db, first, name="First Co deal", stage="demo_done", assigned_to_id=ae, sdr_id=sdr)
    later = await make_deal(db, second, name="Second Co deal", stage="qualified_lead", assigned_to_id=ae, sdr_id=sdr)
    for moved, stage in ((deal, "demo_scheduled"), (deal, "demo_done"), (later, "demo_scheduled"), (later, "qualified_lead")):
        await insert_row(db, "deal_stage_history", deal_id=moved, from_stage=None, to_stage=stage, changed_at=now - (OLD if moved == later and stage == "demo_scheduled" else RECENT))
    await db.commit()
    return {"admin": token_for(admin, role="admin"), "sdr": token_for(sdr, role="sdr"), "ae": token_for(ae, role="ae"), "sdr_id": sdr, "ae_id": ae}


async def _get(api, path, who, **params):
    response = await api.get(path, params={"window_days": 7, **params}, headers=bearer(who))
    assert response.status_code == 200, response.text
    return response.json()


def _count(body, key):
    steps = {step["key"]: step["count"] for step in body["steps"]}
    tiles = {"people_reached": body["activity"]["reached"], "people_responded": body["activity"]["responded"], "new_meetings": body["activity"]["new_meetings"]}
    return steps[key] if key in steps else tiles[key]


async def _listed(api, kind, who, key, **params):
    body = await _get(api, PAGES[kind], who, drill=key, drill_days=7, limit=100, **{k: v for k, v in params.items()})
    if "columns" in body:
        return {card["id"] for column in body["columns"] for card in column["deals"]}
    assert body.get("total", len(body["items"])) == len(body["items"])
    return {item["id"] for item in body["items"]}


async def test_every_count_on_my_numbers_is_the_length_of_the_list_it_opens(api, db_session):
    from gtm.modules.analytics.drill import KINDS

    w = await _world(db_session)
    seen = {}
    for who, role in (("sdr", "sdr"), ("ae", "ae")):
        body = await _get(api, "/api/v2/analytics/mine", w[who])
        for key, kind in KINDS.items():
            if key not in {step["key"] for step in body["steps"]} and key not in ("people_reached", "people_responded", "new_meetings"):
                continue
            ids = await _listed(api, kind, w[who], key)
            assert len(ids) == _count(body, key), (role, key)
            seen[(role, key)] = len(ids)
    # The world has something behind the interesting ones, so equal is not just zero equals zero.
    assert seen[("sdr", "reached")] == 2 and seen[("sdr", "responded")] == 2 and seen[("sdr", "assigned")] == 1 and seen[("sdr", "prospected")] == 1
    assert seen[("sdr", "meeting")] == 1 and seen[("sdr", "demo_done")] == 1 and seen[("ae", "new_meetings")] == 1
    assert seen[("sdr", "people_reached")] == 3 and seen[("sdr", "people_responded")] == 2  # the deleted account's person is not listed or counted


async def test_the_calls_and_emails_tiles_are_the_length_of_their_lists(api, db_session):
    w = await _world(db_session)
    body = await _get(api, "/api/v2/analytics/mine", w["sdr"])
    for kind, count in (("calls", body["activity"]["calls"]), ("emails", body["activity"]["emails"])):
        listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["sdr"], kind=kind)
        assert listed["total"] == len(listed["items"]) == count and count > 0, kind
        assert {item["channel"] for item in listed["items"]} == {kind[:-1]}


async def test_a_figure_that_is_nobody_elses_to_open_is_refused_without_the_scorecards_right(api, db_session):
    w = await _world(db_session)
    for kind, path in PAGES.items():
        key = {"accounts": "reached", "people": "people_reached", "deals": "meeting"}[kind]
        mine = await api.get(path, params={"drill": key, "drill_user": str(w["ae_id"])}, headers=bearer(w["sdr"]))
        assert mine.status_code == 403, kind
        assert (await api.get(path, params={"drill": key, "drill_user": str(w["sdr_id"])}, headers=bearer(w["sdr"]))).status_code == 200
        assert (await api.get(path, params={"drill": key, "drill_user": str(w["sdr_id"])}, headers=bearer(w["admin"]))).status_code == 200
        assert (await api.get(path, params={"drill": "nonsense"}, headers=bearer(w["admin"]))).status_code == 422
    assert (await api.get("/api/v2/analytics/mine/activity-rows", params={"kind": "calls", "user_id": str(w["ae_id"])}, headers=bearer(w["sdr"]))).status_code == 403
    # A measure belongs to one kind of page.
    assert (await api.get(PAGES["deals"], params={"drill": "reached"}, headers=bearer(w["admin"]))).status_code == 422
