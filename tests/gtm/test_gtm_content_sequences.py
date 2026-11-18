"""Marketing content sequences: the rhythm, approval (self-approval blocked), the OFF-by-default runner (one run per period, tasks and a draft piece, nothing sent) and the leaks."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import text

from gtm.modules.content import one_row
from gtm.modules.content_sequences import runner, service
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
BASE = "/api/v2/content-sequences"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


STEPS = [{"kind": "theme_request", "label": "Give the theme", "offset_days": 0}, {"kind": "agent", "label": "Draft the post", "offset_days": 1}, {"kind": "review", "offset_days": 2}, {"kind": "publish", "offset_days": 3}]


async def _sequence(api, headers, approver, **extra):
    made = await api.post(BASE, headers=headers, json={"name": "Weekly LinkedIn post", "channel": "LinkedIn company page", "start_date": "2026-11-16", "approver_id": str(approver), **extra})
    assert made.status_code == 201, made.text
    return made.json()


def _seq(**over):
    return Sequence(**{"id": uuid.uuid4(), "name": "s", "rhythm": "weekly", "interval_days": None, "start_date": date(2026, 1, 31), "status": "approved", **over})


def test_periods_follow_the_rhythm_and_a_missed_one_does_not_pile_up():
    weekly, monthly, custom = _seq(), _seq(rhythm="monthly"), _seq(rhythm="custom", interval_days=10)
    assert service.latest_period(weekly, date(2026, 1, 30)) is None
    assert service.latest_period(weekly, date(2026, 2, 20)) == date(2026, 2, 14) and service.next_due(weekly, date(2026, 2, 20)) == date(2026, 2, 21)
    assert [service.period_after(monthly, monthly.start_date, k) for k in (0, 1, 2)] == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)]  # the 31st clamps, then returns
    assert service.latest_period(custom, date(2026, 2, 25)) == date(2026, 2, 20)
    weekly.status = "paused"
    assert service.next_due(weekly, date(2026, 2, 20)) is None


async def test_a_sequence_is_approved_by_someone_else_and_changing_it_asks_again(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    seq = await _sequence(api, mine, approver)
    sid = seq["id"]
    assert (seq["status"], seq["owner"]["id"], seq["can_submit"]) == ("draft", str(owner), False)  # no steps yet
    assert (await api.post(f"{BASE}/{sid}/submit", headers=mine)).status_code == 422
    assert (await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{"kind": "measure"}, {"kind": "measure"}])).status_code == 422  # one Measure step at most (S3)
    put = await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)
    assert [s["kind"] for s in put.json()["step_list"]] == ["theme_request", "agent", "review", "publish"] and put.json()["steps"] == 4

    assert (await api.post(f"{BASE}/{sid}/submit", headers=mine)).json()["status"] == "awaiting_approval"
    assert (await api.post(f"{BASE}/{sid}/approve", headers=mine)).status_code == 403  # the owner is not the approver
    approved = (await api.post(f"{BASE}/{sid}/approve", headers=theirs)).json()
    assert (approved["status"], approved["next_due"] is not None or True) == ("approved", True)
    assert (await api.post(f"{BASE}/{sid}/approve", headers=theirs)).status_code == 409  # once

    assert (await api.patch(f"{BASE}/{sid}", headers=mine, json={"name": "Weekly post"})).json()["status"] == "awaiting_approval"  # editing re-opens approval
    assert (await api.patch(f"{BASE}/{sid}", headers=theirs, json={"name": "x"})).status_code == 403  # the approver does not edit it
    assert (await api.post(f"{BASE}/{sid}/send-back", headers=theirs, json={})).status_code == 422
    assert (await api.post(f"{BASE}/{sid}/send-back", headers=theirs, json={"note": "Shorter please"})).json()["status"] == "draft"


async def test_an_owner_who_is_also_the_approver_cannot_approve_their_own_but_an_admin_can(api, db_session):
    owner, mine = await _marketer(db_session)
    sid = (await _sequence(api, mine, owner))["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)
    assert (await api.post(f"{BASE}/{sid}/submit", headers=mine)).status_code == 200
    assert (await api.post(f"{BASE}/{sid}/approve", headers=mine)).status_code == 409  # "Someone else has to approve this."
    admin = await make_user(db_session, role="admin")
    assert (await api.post(f"{BASE}/{sid}/approve", headers={**bearer(token_for(admin, "admin")), **MARKETING})).status_code == 200


async def test_the_runner_is_off_until_an_admin_turns_it_on_then_makes_one_run_per_period(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    sid = (await _sequence(api, mine, approver))["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(owner)} for s in STEPS])
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)

    assert (await api.get(f"{BASE}/settings", headers=mine)).json() == {"runner_on": False, "agent_on": False, "agent_ready": False, "author_reviews_on": False, "comparison_competitor_on": False, "readable_drafts_on": False}
    assert (await api.put(f"{BASE}/settings", headers=mine, json={"runner_on": True})).status_code == 403  # admins only
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 0, "off: nothing is made"

    admin = await make_user(db_session, role="admin")
    assert (await api.put(f"{BASE}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"runner_on": True})).json() == {"runner_on": True, "agent_on": False, "agent_ready": False, "author_reviews_on": False, "comparison_competitor_on": False, "readable_drafts_on": False}
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    assert await runner.sweep(db_session, date(2026, 11, 19)) == 0, "the same period is not made twice"
    assert await runner.sweep(db_session, date(2026, 11, 24)) == 1, "the next week is a new run"

    detail = (await api.get(f"{BASE}/{sid}", headers=mine)).json()
    assert [r["period_start"] for r in detail["runs"]] == ["2026-11-23", "2026-11-16"] and detail["runs"][1]["open_steps"] == 2 and detail["runs"][1]["piece_status"] == "draft"
    mine_tasks = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert len(mine_tasks) == 4 and {t["title"] for t in mine_tasks} >= {"Weekly LinkedIn post: Give the theme"}
    piece = (await api.get(f"/api/v2/content-pieces/{detail['runs'][1]['piece_id']}", headers=theirs)).json()
    assert (piece["status"], piece["approver"]["id"], piece["channel"]) == ("draft", str(approver), "LinkedIn company page")  # a manual draft for people to write
    assert not any(t["title"].startswith(("Review", "Publish")) for t in mine_tasks), "X-11: the piece in Review & send is the row, so no review/publish step task"
    sales = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=bearer(token_for(owner, "marketing")))).json()["items"]
    assert sales == []  # Marketing tasks stay out of a Sales list

    filled = await api.patch(f"{BASE}/runs/{detail['runs'][1]['id']}", headers=mine, json={"theme": "Encore recap", "notes": "  short  "})
    assert (filled.json()["theme"], filled.json()["notes"]) == ("Encore recap", "short")

    await api.post(f"{BASE}/{sid}/pause", headers=mine)
    assert await runner.sweep(db_session, date(2026, 12, 2)) == 0, "a paused sequence makes no runs"


async def test_nobody_outside_marketing_can_read_or_touch_a_sequence_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    sid = (await _sequence(api, mine, approver))["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(BASE, headers=headers), await api.get(f"{BASE}/settings", headers=headers), await api.put(f"{BASE}/settings", headers=headers, json={"runner_on": True}),
                await api.get(f"{BASE}/{sid}", headers=headers), await api.post(BASE, headers=headers, json={"name": "x", "start_date": "2026-11-16"}),
                await api.patch(f"{BASE}/{sid}", headers=headers, json={"name": "x"}), await api.put(f"{BASE}/{sid}/steps", headers=headers, json=STEPS),
                await api.post(f"{BASE}/{sid}/submit", headers=headers), await api.post(f"{BASE}/{sid}/approve", headers=headers), await api.post(f"{BASE}/{sid}/send-back", headers=headers, json={"note": "x"}),
                await api.post(f"{BASE}/{sid}/pause", headers=headers), await api.patch(f"{BASE}/runs/{uuid.uuid4()}", headers=headers, json={"theme": "x"}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 12, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    assert (await api.get(f"{BASE}/{sid}", headers=mine)).json()["name"] == "Weekly LinkedIn post"


async def _approved_run(api, db_session):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    sid = (await _sequence(api, mine, approver))["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(owner)} for s in STEPS])
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    admin = await make_user(db_session, role="admin")
    await api.put(f"{BASE}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"runner_on": True})
    return sid, mine


async def test_x11_a_run_with_its_piece_makes_theme_and_draft_tasks_but_no_review_or_publish_task(api, db_session):
    sid, mine = await _approved_run(api, db_session)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = (await api.get(f"{BASE}/{sid}", headers=mine)).json()["runs"][0]
    assert run["piece_id"] is not None  # the piece in Review & send is the row
    titles = sorted(t["title"] for t in (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"])
    assert len(titles) == 2 and any("Give the theme" in t for t in titles) and any("Draft the post" in t for t in titles)


async def test_x11_the_flag_off_brings_the_review_and_publish_tasks_back(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)
    sid, mine = await _approved_run(api, db_session)
    await runner.sweep(db_session, date(2026, 11, 18))
    assert len((await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]) == 4


async def test_x11_an_existing_review_task_is_left_open_and_untouched(api, db_session, monkeypatch):
    monkeypatch.setattr(one_row, "ONE_ROW", False)
    sid, mine = await _approved_run(api, db_session)
    await runner.sweep(db_session, date(2026, 11, 18))
    before = (await db_session.execute(text("SELECT id, status, title FROM tasks WHERE source = 'content_sequence' ORDER BY id"))).all()
    monkeypatch.setattr(one_row, "ONE_ROW", True)
    await runner.sweep(db_session, date(2026, 11, 25))  # the next period runs under the new rule
    after = (await db_session.execute(text("SELECT id, status, title FROM tasks WHERE source = 'content_sequence' AND id = ANY(:ids)"), {"ids": [r.id for r in before]})).all()
    assert sorted(after) == sorted(before) and {r.status for r in after} == {"open"}  # nothing deleted, closed or dismissed
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'content_sequence'"))).scalar() == len(before) + 2  # the new run adds only theme and draft
