"""GET /marketing/my-day (X-11): the gate, the Team tab for leaders only, counts equal the list, tabs and tag chips; Sales' queue is untouched."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.platform import workspace
from gtm.platform.clock import local_day
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/marketing/my-day"


async def _person(session, role, name=None):
    user = await make_user(session, role=role, **({"name": name} if name else {}))
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _task(session, owner, title, due, status="open", source="manual", entity="marketing", completed=None, payload=None):
    tid = uuid.uuid4()
    now = utc_now_naive()
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, due_at, completed_at, assigned_to_id, created_by_id, action_payload, created_at, updated_at, workspace) "
        "VALUES (:id, :e, :id, 'manual', :t, :s, 'medium', :src, :due, :c, :o, :o, CAST(:p AS jsonb), :n, :n, 'marketing')"), {"p": json.dumps(payload or {}), "id": tid, "e": entity, "t": title, "s": status, "src": source, "due": due, "c": completed, "o": owner, "n": now})
    return str(tid)


async def test_lists_groups_counts_and_tags_and_the_count_equals_the_list(api, db_session):
    me, headers = await _person(db_session, "marketing")
    now = local_day("UTC").now
    late = await _task(db_session, me, "Late", now - timedelta(days=3))
    await _task(db_session, me, "Audit thing", now + timedelta(seconds=5), source="audit_finding", payload={"finding_id": str(uuid.uuid4())})
    await _task(db_session, me, "Far away", now + timedelta(days=30))
    await _task(db_session, me, "Undated", None)
    body = (await api.get(f"{URL}?tz=UTC", headers=headers)).json()
    assert body["tab"] == "my_day" and body["team"] is None
    assert [i["title"] for i in body["items"]] == ["Late", "Fix: Audit thing", "Undated"] and body["items"][0]["task_id"] == late
    assert body["items"][-1]["group"] == "no_date" and body["items"][-1]["due_on"] is None  # the No date group is last
    assert body["counts"] == {"no_date": 1, "overdue": 1, "today": 1 if body["items"][1]["group"] == "today" else 0, "this_week": 0 if body["items"][1]["group"] == "today" else 1, "later": 1, "to_approve": 0, "open": 3}
    assert body["counts"]["open"] == len(body["items"])
    assert {t["tag"]: t["n"] for t in body["tags"]} == {"task": 2, "audit_finding": 1}
    only = (await api.get(f"{URL}?tz=UTC&tag=audit_finding", headers=headers)).json()
    assert [i["title"] for i in only["items"]] == ["Fix: Audit thing"] and {t["tag"] for t in only["tags"]} == {"task", "audit_finding"}  # chips are counted before the filter
    assert [i["title"] for i in (await api.get(f"{URL}?tz=UTC&tab=upcoming", headers=headers)).json()["items"]] == ["Far away", "Undated"]  # undated items are on Upcoming too, at the bottom


async def test_done_tab_newest_first(api, db_session):
    me, headers = await _person(db_session, "marketing")
    now = utc_now_naive()
    await _task(db_session, me, "Older", now, status="completed", completed=now - timedelta(days=2))
    await _task(db_session, me, "Newer", now, status="completed", completed=now - timedelta(seconds=5))
    await _task(db_session, me, "Dismissed", now, status="dismissed", completed=now)
    assert [i["title"] for i in (await api.get(f"{URL}?tab=done", headers=headers)).json()["items"]] == ["Newer", "Older"]


async def test_team_tab_is_for_leaders_only(api, db_session):
    head, head_h = await _person(db_session, "marketing_head", "Raghav")
    me, me_h = await _person(db_session, "marketing", "Asha")
    await _task(db_session, me, "Old", utc_now_naive() - timedelta(days=60))
    assert (await api.get(f"{URL}?tab=team", headers=me_h)).status_code == 403
    body = (await api.get(f"{URL}?tab=team", headers=head_h)).json()
    assert {r["name"]: (r["open"], r["overdue"]) for r in body["team"]}["Asha"] == (1, 1) and body["items"] == []
    assert body["stale_approvals"] == [] and all("approvals_waiting" in r for r in body["team"])
    assert (await api.get(f"{URL}?tab=my_day", headers=head_h)).json()["stale_approvals"] is None


async def test_team_tab_lists_approvals_waiting_more_than_two_days(api, db_session):
    head, head_h = await _person(db_session, "marketing_head", "Raghav")
    me, _ = await _person(db_session, "marketing", "Asha")
    old = await _task(db_session, me, "Old approval", None, status="needs_approval")
    await _task(db_session, me, "New approval", None, status="needs_approval")
    await db_session.execute(text("UPDATE tasks SET updated_at = :u, approver_id = :a WHERE id = :t"), {"u": utc_now_naive() - timedelta(days=4), "a": head, "t": old})
    body = (await api.get(f"{URL}?tab=team", headers=head_h)).json()
    assert [(a["title"], a["owner_name"], a["open_as"], a["open_id"]) for a in body["stale_approvals"]] == [("Old approval", "Asha", "task", old)]
    assert {r["name"]: r["approvals_waiting"] for r in body["team"]}["Raghav"] == 1


async def test_sales_people_are_refused_and_the_sales_queue_keeps_its_shape(api, db_session):
    ae = await make_user(db_session, role="ae")
    sales = bearer(token_for(ae, "ae"))
    assert (await api.get(URL, headers=sales)).status_code == 403
    assert (await api.get(URL, headers={**sales, **MARKETING})).status_code == 403
    queue = (await api.get("/api/v2/tasks/queue?scope=mine", headers=sales)).json()
    assert set(queue) == {"items", "counts"} and set(queue["counts"]) == {"open", "overdue", "today", "upcoming", "no_date", "done", "needs_approval"}
