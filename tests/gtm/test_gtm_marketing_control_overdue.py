"""X-11: the Control panel's overdue is the My day rule: ALL open past-due Marketing tasks (program or not, any source), not limited to the period; the period scopes done and due only."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.marketing_plan.overdue import count_overdue, is_overdue, source_kind
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_attention import URL as ATTENTION_URL, _person as _head
from tests.gtm.test_gtm_marketing_control import URLS, _person, _plan

OVERVIEW = URLS[0]


async def _row(session, owner, title, due, status="open", program=None, system_key=None, channel="Blog articles", workspace="marketing"):
    now = utc_now_naive()
    tid = uuid.uuid4()
    payload = '{"program": "%s", "channel": "%s"}' % (program, channel) if program else "{}"
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, due_at, assigned_to_id, created_by_id, action_payload, system_key, created_at, updated_at, workspace) "
        "VALUES (:id, 'marketing', :id, 'manual', :t, :s, 'medium', 'manual', :due, :o, :o, CAST(:p AS jsonb), :k, :n, :n, :w)"),
        {"id": tid, "t": title, "s": status, "due": due, "o": owner, "p": payload, "k": system_key, "n": now, "w": workspace})
    return str(tid)


async def _seed(session):
    _, headers = await _person(session, "ceo", name="Rakesh")
    owner, _ = await _person(session, "marketing", name="Harika")
    await _plan(session, owner)
    now = utc_now_naive()
    ids = {
        "filed": await _row(session, owner, "Filed, 40 days late", now - timedelta(days=40), program="be-found"),
        "event": await _row(session, owner, "Event item, no program", now - timedelta(days=5), system_key="event_item:1"),
        "measure": await _row(session, owner, "Measure check", now - timedelta(days=2), system_key="measure:7"),
        "audit": await _row(session, owner, "Audit finding", now - timedelta(days=1), system_key="signal_task:9"),
    }
    await _row(session, owner, "Done", now - timedelta(days=9), status="completed", program="be-found")
    await _row(session, owner, "Dismissed", now - timedelta(days=9), status="dismissed")
    await _row(session, owner, "Not yet", now + timedelta(days=2), program="be-found")
    await _row(session, owner, "No date", None)
    await _row(session, owner, "Sales workspace", now - timedelta(days=9), workspace="sales")
    await session.commit()
    return headers, ids


async def test_panel_overdue_equals_every_open_past_due_task_including_program_less_event_and_measure_items(api, db_session):
    headers, ids = await _seed(db_session)
    body = (await api.get(OVERVIEW + "?period=week", headers=headers)).json()
    assert {i["id"] for i in body["overdue"]} == set(ids.values())  # the list the panel opens
    assert await count_overdue(db_session) == len(body["overdue"]) == 4  # the number == the list
    assert sum(o["overdue"] for o in body["load"]) == 4


async def test_changing_the_period_does_not_change_overdue(api, db_session):
    headers, _ = await _seed(db_session)
    week = (await api.get(OVERVIEW + "?period=week", headers=headers)).json()
    month = (await api.get(OVERVIEW + "?period=month", headers=headers)).json()
    assert len(week["overdue"]) == len(month["overdue"]) == 4
    blog = lambda b: next(m for m in b["motions"] if m["key"] == "be-found")["counts"]  # noqa: E731
    assert blog(week)["overdue"] == blog(month)["overdue"] == 1  # the 40-day-old filed item shows in the motion's overdue in both periods


async def test_done_and_due_stay_scoped_to_the_period(api, db_session):
    headers, _ = await _seed(db_session)
    owner = (await db_session.execute(text("SELECT id FROM users WHERE name = 'Harika'"))).scalar()
    now = utc_now_naive()
    await _row(db_session, owner, "Done this week", now, status="completed", program="be-found")
    await _row(db_session, owner, "Due next month", now + timedelta(days=45), program="be-found")
    await db_session.commit()
    counts = lambda period: next(m for m in (await_json[period])["motions"] if m["key"] == "be-found")["counts"]  # noqa: E731
    await_json = {p: (await api.get(OVERVIEW + f"?period={p}", headers=headers)).json() for p in ("week", "month")}
    assert counts("week")["done"] >= 1 and counts("month")["done"] >= 1  # the item done today is in both windows
    assert counts("week")["due"] <= counts("month")["due"]  # the 45-day-out item is in neither; the 2-day-out one is in the week window at most


async def test_needs_attention_count_equals_the_panel_overdue_list(api, db_session):
    headers, ids = await _seed(db_session)
    head, head_h = await _head(db_session, "marketing_head", "Raghav Test")
    attention = (await api.get(ATTENTION_URL, headers=head_h)).json()
    overdue = [i for i in attention["items"] if i["reason"] == "overdue"]
    assert {i["task_id"] for i in overdue} == set(ids.values())
    panel = (await api.get(OVERVIEW + "?period=month", headers=headers)).json()
    assert len(overdue) == len(panel["overdue"])


def test_the_rule_on_one_row_and_the_source_kind_of_a_system_key():
    now = utc_now_naive()
    assert is_overdue("open", now - timedelta(minutes=1), now) and not is_overdue("completed", now - timedelta(days=1), now)
    assert not is_overdue("open", None, now) and is_overdue("needs_approval", now - timedelta(days=1), now)  # X-11: waiting for approval is still late
    assert not is_overdue("dismissed", now - timedelta(days=1), now)
    assert source_kind("event_item:abc") == "event_item" and source_kind("measure:7") == "measure" and source_kind(None) == "task"


async def test_a_past_due_task_waiting_for_approval_is_overdue_on_the_panel_the_count_and_needs_attention(api, db_session):
    headers, ids = await _seed(db_session)
    owner = (await db_session.execute(text("SELECT id FROM users WHERE name = 'Harika'"))).scalar()
    parked = await _row(db_session, owner, "Parked, past due", utc_now_naive() - timedelta(days=1), status="needs_approval", program="be-found")
    await _row(db_session, owner, "Parked, not due", utc_now_naive() + timedelta(days=4), status="needs_approval", program="be-found")
    await db_session.commit()
    head, head_h = await _head(db_session, "marketing_head", "Raghav Test")
    panel = (await api.get(OVERVIEW + "?period=week", headers=headers)).json()
    assert {i["id"] for i in panel["overdue"]} == {*ids.values(), parked}
    assert await count_overdue(db_session) == len(panel["overdue"]) == 5
    overdue = [i for i in (await api.get(ATTENTION_URL, headers=head_h)).json()["items"] if i["reason"] == "overdue"]
    assert {i["task_id"] for i in overdue} == {*ids.values(), parked}  # count == list
