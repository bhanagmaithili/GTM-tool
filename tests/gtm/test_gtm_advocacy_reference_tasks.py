"""D41-2/D41-3: the reference customer's account owner gets a task to answer, the person who asked gets one to hold the call after approval, and every one closes when the request is answered,
cancelled or the call is given. Task rows only: nothing is sent."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text

from gtm.modules.advocacy import reference
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_advocacy_reference import BASE, _customer, _grant, _in_pool, _marketer

NOW = datetime(2026, 11, 18, 10, 0)


async def _tasks(db_session, request_id):
    rows = await db_session.execute(text("SELECT system_key, status, assigned_to_id, workspace, due_at FROM tasks WHERE source = 'reference_request' AND system_key LIKE :k ORDER BY system_key"), {"k": f"%{request_id}%"})
    return {r[0].rsplit(":", 1)[1]: r for r in rows}


async def _picked(api, db_session):
    requester, marketing = await _marketer(db_session)
    owner = await make_user(db_session, role="ae")
    owner_headers = bearer(token_for(owner, "ae"))
    customer = await _customer(db_session, "Encore Co", owner)
    await _grant(api, marketing, customer)
    entry = await _in_pool(api, marketing, customer)
    request = (await api.post(f"{BASE}/requests", headers=marketing, json={"need": "Reference for a fintech"})).json()
    chosen = await api.post(f"{BASE}/requests/{request['id']}/choose", headers=marketing, json={"pool_id": entry["id"]})
    assert chosen.status_code == 200, chosen.text
    return request["id"], requester, owner, owner_headers, marketing


async def test_the_owner_has_a_task_to_answer_and_the_requester_one_to_hold_the_call_and_it_closes_when_the_call_is_given(api, db_session):
    rid, requester, owner, owner_headers, marketing = await _picked(api, db_session)
    seen = await _tasks(db_session, rid)
    assert list(seen) == ["answer"] and seen["answer"][1:4] == ("open", owner, "sales")
    await api.post(f"{BASE}/requests/{rid}/choose", headers=marketing, json={"pool_id": (await api.get(f"{BASE}/pool", headers=marketing)).json()[0]["id"]})  # picking again does not double the task
    assert len(await _tasks(db_session, rid)) == 1

    assert (await api.post(f"{BASE}/requests/{rid}/approve", headers=owner_headers)).status_code == 200
    seen = await _tasks(db_session, rid)
    assert seen["answer"][1] == "completed" and seen["call"][1:4] == ("open", requester, "marketing")

    request = await reference.get(db_session, uuid.UUID(rid))
    await reference.mark_call(db_session, request, on=NOW.date(), meeting_id=None, by=None, now=NOW, why="Found in a synced meeting")
    await db_session.commit()
    assert (await _tasks(db_session, rid))["call"][1] == "completed"  # the call shows in a synced meeting: its task closes


async def test_a_declined_or_cancelled_request_closes_its_tasks(api, db_session):
    rid, _, _, owner_headers, _ = await _picked(api, db_session)
    assert (await api.post(f"{BASE}/requests/{rid}/decline", headers=owner_headers, json={"note": "Not now"})).status_code == 200
    assert {k: v[1] for k, v in (await _tasks(db_session, rid)).items()} == {"answer": "completed"}
    rid2, _, _, _, marketing2 = await _picked(api, db_session)
    assert (await api.post(f"{BASE}/requests/{rid2}/cancel", headers=marketing2)).status_code == 200
    assert {k: v[1] for k, v in (await _tasks(db_session, rid2)).items()} == {"answer": "completed"}
