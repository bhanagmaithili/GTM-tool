"""Content sequences: a step's own channel and approver, the channel rule, the step editor keeping tasks attached, the runs-in-progress table and the per-channel load."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import text

import pytest

from gtm.modules.content import one_row
from gtm.modules.content_sequences import runner
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequences import BASE, MARKETING, _marketer

STEPS = [{"kind": "theme_request", "label": "Give the theme", "offset_days": 0}, {"kind": "review", "label": "Review the post", "offset_days": 1}, {"kind": "approve", "offset_days": 2}, {"kind": "publish", "offset_days": 3}]


async def _programs(session):
    options = '[{"value": "Be found", "label": "Be found", "items": ["Blog articles", "LinkedIn posts"]}, {"value": "Be there", "label": "Be there", "items": ["Events"]}]'
    await session.execute(text("INSERT INTO picklists (entity, field, options, updated_at) VALUES ('task', 'marketing_program', CAST(:o AS jsonb), now())"), {"o": options})


async def _approved(api, db_session, steps=STEPS, **extra):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    made = await api.post(BASE, headers=mine, json={"name": "Company post", "start_date": "2026-11-16", "approver_id": str(approver), **extra})
    assert made.status_code == 201, made.text
    sid = made.json()["id"]
    put = await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(owner)} for s in steps])
    assert put.status_code == 200, put.text
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    admin = await make_user(db_session, role="admin")
    headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    await api.put(f"{BASE}/settings", headers=headers, json={"runner_on": True})
    return sid, owner, approver, mine, theirs


@pytest.fixture(autouse=True)
def _step_tasks(monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)  # these tests are about the step tasks, which X-11 stops making for a piece in Review & send


async def test_a_program_and_channel_must_be_on_the_list_once_there_is_one_and_any_text_is_kept_before(api, db_session):
    _, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    free = await api.post(BASE, headers=mine, json={"name": "Old way", "channel": "Anything", "start_date": "2026-11-16"})
    assert free.status_code == 201  # nobody has set the list up: nothing to check against, as before
    await _programs(db_session)
    body = {"name": "New", "start_date": "2026-11-16", "approver_id": str(approver)}
    assert (await api.post(BASE, headers=mine, json={**body, "program": "Nope"})).status_code == 422
    assert (await api.post(BASE, headers=mine, json={**body, "program": "Be found", "channel": "Events"})).status_code == 422  # Events is another program's
    assert (await api.post(BASE, headers=mine, json={**body, "channel": "Nowhere"})).status_code == 422
    ok = await api.post(BASE, headers=mine, json={**body, "program": "Be found", "channel": "LinkedIn posts"})
    assert ok.status_code == 201 and (ok.json()["program"], ok.json()["channel"]) == ("Be found", "LinkedIn posts")
    assert (await api.patch(f"{BASE}/{ok.json()['id']}", headers=mine, json={"channel": "Events"})).status_code == 422
    assert (await api.patch(f"{BASE}/{free.json()['id']}", headers=mine, json={"name": "Renamed"})).status_code == 200  # an old sequence keeps its text until its channel is touched


async def test_a_step_can_have_its_own_channel_and_an_approve_step_its_own_approver_and_the_task_follows(api, db_session):
    await _programs(db_session)
    owner, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    other, _ = await _marketer(db_session, "marketing_head")
    sid = (await api.post(BASE, headers=mine, json={"name": "Post", "start_date": "2026-11-16", "approver_id": str(approver), "program": "Be found", "channel": "LinkedIn posts"})).json()["id"]
    bad = [{"kind": "review", "channel": "Events"}]
    assert (await api.put(f"{BASE}/{sid}/steps", headers=mine, json=bad)).status_code == 422  # not one of the program's
    assert (await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{"kind": "review", "approver_id": str(other)}])).status_code == 422  # only an Approve step
    put = await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{"kind": "review", "channel": "Blog articles"}, {"kind": "approve", "approver_id": str(other), "user_id": str(owner)}])
    steps = put.json()["step_list"]
    assert (steps[0]["channel"], steps[1]["approver"]["id"]) == ("Blog articles", str(other))
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers={**bearer(token_for(approver, "marketing_head")), **MARKETING})
    admin = await make_user(db_session, role="admin")
    await api.put(f"{BASE}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"runner_on": True})
    await runner.sweep(db_session, date(2026, 11, 16))
    rows = (await db_session.execute(text("SELECT title, channel, approver_id FROM tasks WHERE system_key LIKE 'content_run:%' ORDER BY title"))).all()
    assert {r.channel for r in rows if "Review" in r.title} == {"Blog articles"} and {r.channel for r in rows if "Approve" in r.title} == {"LinkedIn posts"}
    assert {str(r.approver_id) for r in rows if "Approve" in r.title} == {str(other)}


async def test_the_step_editor_keeps_the_tasks_already_made_when_a_step_moves(api, db_session):
    sid, owner, approver, mine, theirs = await _approved(api, db_session)
    await runner.sweep(db_session, date(2026, 11, 16))
    before = (await db_session.execute(text("SELECT count(*) FROM tasks WHERE system_key LIKE 'content_run:%' AND status = 'open'"))).scalar()
    detail = (await api.get(f"{BASE}/{sid}", headers=mine)).json()
    swapped = [detail["step_list"][i] for i in (0, 2, 1, 3)]
    put = await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{k: s[k] for k in ("kind", "label", "offset_days", "channel")} | {"user_id": s["user_id"]} for s in swapped])
    assert put.status_code == 200 and put.json()["status"] == "awaiting_approval"
    assert [s["kind"] for s in put.json()["step_list"]] == ["theme_request", "approve", "review", "publish"]
    assert {s["id"] for s in put.json()["step_list"]} == {s["id"] for s in detail["step_list"]}  # same steps, same ids: the open tasks stay attached
    assert before == 4


async def test_a_run_past_its_day_shows_the_step_it_is_at_and_overdue_and_the_channel_counts_the_due_item(api, db_session):
    await _programs(db_session)
    sid, owner, approver, mine, theirs = await _approved(api, db_session, program="Be found", channel="LinkedIn posts")
    await runner.sweep(db_session, date(2026, 11, 16))
    await db_session.execute(text("UPDATE tasks SET status = 'done' WHERE system_key LIKE 'content_run:%' AND title LIKE '%Give the theme%'"))
    await db_session.execute(text("UPDATE tasks SET due_at = now() - interval '2 days' WHERE system_key LIKE 'content_run:%' AND title LIKE '%Review%'"))
    await db_session.execute(text("UPDATE tasks SET due_at = now() + interval '5 days' WHERE system_key LIKE 'content_run:%' AND (title LIKE '%Approve%' OR title LIKE '%Publish%')"))
    rows = (await api.get(f"{BASE}/runs/in-progress", headers=mine)).json()
    assert len(rows) == 1
    run = rows[0]
    assert (run["step_position"], run["step_total"], run["step_kind"], run["overdue"], run["days_late"]) == (2, 4, "review", True, 2)
    assert (run["sequence_name"], run["channel"], run["owner"]["id"]) == ("Company post", "LinkedIn posts", str(owner))
    load = (await api.get(f"{BASE}/by-channel", headers=mine)).json()
    assert load == [{"program": "Be found", "channel": "LinkedIn posts", "sequences": 1, "due_items": 1, "overdue_items": 1, "runs_in_progress": 1}]
    items = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert any("Review" in t["title"] for t in items)  # the overdue step is in its person's task list


async def test_days_late_counts_in_the_assignees_own_day_at_half_past_midnight_in_india(api, db_session, monkeypatch):
    from datetime import datetime

    from gtm.modules.content_sequences import overview

    await _programs(db_session)
    _, _, _, mine, _ = await _approved(api, db_session, program="Be found", channel="LinkedIn posts")
    await runner.sweep(db_session, date(2026, 11, 16))
    await db_session.execute(text("UPDATE tasks SET status = 'done' WHERE system_key LIKE 'content_run:%' AND title LIKE '%Give the theme%'"))
    await db_session.execute(text("UPDATE tasks SET due_at = '2026-11-16 12:00:00' WHERE system_key LIKE 'content_run:%' AND title LIKE '%Review%'"))  # 17:30 on 16 Nov in India
    # 00:30 on 18 Nov in India is still 17 Nov in UTC: two days late, not one.
    monkeypatch.setattr(overview, "utc_now_naive", lambda: datetime(2026, 11, 17, 19, 0))
    run = (await api.get(f"{BASE}/runs/in-progress", headers=mine)).json()[0]
    assert (run["overdue"], run["days_late"], run["due_on"]) == (True, 2, "2026-11-16")
    monkeypatch.setattr(overview, "utc_now_naive", lambda: datetime(2026, 11, 17, 5, 0))  # 10:30 on 17 Nov in India: one day late
    assert (await api.get(f"{BASE}/runs/in-progress", headers=mine)).json()[0]["days_late"] == 1


async def test_the_new_reads_are_marketing_only_and_the_edits_are_for_its_owner(api, db_session):
    sid, owner, approver, mine, theirs = await _approved(api, db_session)
    assert (await api.put(f"{BASE}/{sid}/steps", headers=theirs, json=STEPS)).status_code == 403  # the approver does not edit it
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.get(f"{BASE}/runs/in-progress", headers=headers), await api.get(f"{BASE}/by-channel", headers=headers), await api.put(f"{BASE}/{sid}/steps", headers=headers, json=[{"kind": "review", "channel": "x"}])]
            assert [c.status_code for c in calls] == [403] * 3, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    assert (await api.get(f"{BASE}/runs/in-progress", headers=mine)).status_code == 200 and uuid.UUID(sid)


async def test_the_theme_task_asks_in_the_sequences_own_words_and_keeps_its_usual_wording_when_there_are_none(api, db_session):
    sid, _, _, mine, _ = await _approved(api, db_session, theme_request="  Pick this week's customer story and the angle  ")
    detail = (await api.get(f"{BASE}/{sid}", headers=mine)).json()
    assert detail["theme_request"] == "Pick this week's customer story and the angle"  # trimmed
    await runner.sweep(db_session, date(2026, 11, 16))
    theme = (await db_session.execute(text("SELECT title, description FROM tasks WHERE title LIKE '%Give the theme%' AND description IS NOT NULL"))).all()
    assert [(t.title, t.description) for t in theme] == [("Company post: Give the theme", "Pick this week's customer story and the angle")]
    others = (await db_session.execute(text("SELECT description FROM tasks WHERE title NOT LIKE '%Give the theme%' AND system_key LIKE 'content_run:%'"))).scalars().all()
    assert others and all(d is None for d in others)  # only the theme task carries it

    changed = await api.patch(f"{BASE}/{sid}", headers=mine, json={"theme_request": "   "})
    assert changed.status_code == 200 and changed.json()["theme_request"] is None and changed.json()["status"] == "awaiting_approval"  # cleared; a change asks for approval again
    assert (await api.post(BASE, headers=mine, json={"name": "Plain", "start_date": "2026-11-16", "theme_request": "x" * 2001})).status_code == 422


async def test_a_share_kit_step_is_accepted_in_a_sequence(api, db_session):
    owner, headers = await _marketer(db_session)
    approver, _ = await _marketer(db_session)
    seq = (await api.post(BASE, headers=headers, json={"name": "Weekly post", "start_date": "2026-11-16", "approver_id": str(approver)})).json()
    steps = [{"kind": "publish", "offset_days": 0}, {"kind": "share_kit", "label": "Share it with staff", "offset_days": 1}]
    put = await api.put(f"{BASE}/{seq['id']}/steps", headers=headers, json=steps)
    assert put.status_code == 200, put.text
    assert [s["kind"] for s in put.json()["step_list"]] == ["publish", "share_kit"]
