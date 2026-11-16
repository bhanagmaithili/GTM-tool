"""Marketing task approvals: a task with an approver waits for them; only they (or an admin) approve or send it back; a repeating task makes its next one; the default approver Setting."""
from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from gtm.modules.tasks import flow
from gtm.platform.errors import Forbidden
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_tasks import MARKETING, _marketer

SALES = {}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _task(api, headers, approver, **extra):
    made = await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Encore deck", "approver_id": str(approver), "due_at": "2026-11-20T09:00:00Z", **extra})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _waiting(session, task_id):
    await session.execute(text("UPDATE tasks SET status = 'needs_approval' WHERE id = :id"), {"id": task_id})


def _row(workspace="marketing", approver=None, approved_at=None, status="open"):
    return SimpleNamespace(workspace=workspace, approver_id=approver, approved_at=approved_at, status=status)


def test_only_the_approver_finishes_a_task_that_has_one():
    boss, owner = uuid.uuid4(), uuid.uuid4()
    assert flow.gate(_row(approver=boss), "completed", owner) == "needs_approval"
    assert flow.gate(_row(approver=boss), "completed", boss) == "completed"  # an owner who is the approver
    assert flow.gate(_row(), "completed", owner) == "completed"  # no approver, nothing to wait for
    assert flow.gate(_row(workspace="sales", approver=boss), "completed", owner) == "completed"  # other workspaces are untouched
    assert flow.gate(_row(approver=boss, status="needs_approval"), "completed", owner) == "needs_approval"
    with pytest.raises(Forbidden):
        flow.gate(_row(approver=boss, status="needs_approval"), "dismissed", owner)


def test_the_next_due_date_follows_the_previous_due_date_not_the_day_it_was_finished():
    assert flow.next_due(datetime(2026, 11, 20, 9), "weekly", datetime(2026, 12, 5)) == datetime(2026, 11, 27, 9)
    assert flow.next_due(datetime(2027, 1, 31), "monthly", datetime(2027, 1, 31)) == datetime(2027, 2, 28)
    assert flow.next_due(datetime(2026, 12, 15), "monthly", datetime(2026, 12, 15)) == datetime(2027, 1, 15)
    assert flow.next_due(None, "weekly", datetime(2026, 11, 16)) == datetime(2026, 11, 23)


async def test_a_waiting_task_shows_for_its_approver_and_only_they_approve(api, db_session):
    owner, owner_h = await _marketer(db_session)
    boss, boss_h = await _marketer(db_session, role="marketing_head")
    other, other_h = await _marketer(db_session)
    task = await _task(api, owner_h, boss)
    await _waiting(db_session, task)

    queue = (await api.get("/api/v2/tasks/queue?scope=approving&status=needs_approval", headers=boss_h)).json()
    assert [t["id"] for t in queue["items"]] == [task] and queue["counts"]["needs_approval"] == 1
    assert (await api.get("/api/v2/tasks/queue?scope=approving&status=needs_approval", headers=other_h)).json()["items"] == []
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=owner_h)).json()["items"] == []  # not open any more
    assert [t["id"] for t in (await api.get("/api/v2/tasks/queue?scope=mine&status=needs_approval", headers=owner_h)).json()["items"]] == [task]

    assert (await api.post(f"/api/v2/tasks/marketing/{task}/approve", headers=owner_h)).status_code == 403  # the owner cannot approve their own
    assert (await api.post(f"/api/v2/tasks/marketing/{task}/approve", headers=other_h)).status_code == 403
    done = await api.post(f"/api/v2/tasks/marketing/{task}/approve", headers=boss_h)
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["approved_at"]
    assert (await api.post(f"/api/v2/tasks/marketing/{task}/approve", headers=boss_h)).status_code == 422  # nothing left to approve


async def test_an_admin_may_approve_and_sending_back_needs_a_reason_and_leaves_a_comment(api, db_session):
    owner, owner_h = await _marketer(db_session)
    boss, _ = await _marketer(db_session, role="marketing_head")
    _, admin_h = await _admin(db_session)
    task = await _task(api, owner_h, boss)
    await _waiting(db_session, task)

    assert (await api.post(f"/api/v2/tasks/marketing/{task}/send-back", headers=admin_h, json={"note": "  "})).status_code == 422
    back = await api.post(f"/api/v2/tasks/marketing/{task}/send-back", headers=admin_h, json={"note": "Wrong logo"})
    assert back.status_code == 200 and back.json()["status"] == "open"
    assert (await db_session.execute(text("SELECT body FROM task_comments WHERE task_id = :id"), {"id": task})).scalar() == "Sent back: Wrong logo"
    await _waiting(db_session, task)
    assert (await api.post(f"/api/v2/tasks/marketing/{task}/approve", headers=admin_h)).json()["status"] == "completed"


async def test_a_repeating_task_makes_its_next_on_approval_once(api, db_session):
    owner, owner_h = await _marketer(db_session)
    boss, boss_h = await _marketer(db_session, role="marketing_head")
    task = await _task(api, owner_h, boss, recurrence="weekly")
    await _waiting(db_session, task)
    await api.post(f"/api/v2/tasks/marketing/{task}/approve", headers=boss_h)

    mine = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=owner_h)).json()["items"]
    assert [(t["title"], t["recurrence"], t["due_at"][:10], t["approver"]["id"]) for t in mine] == [("Encore deck", "weekly", "2026-11-27", str(boss))]
    assert await flow.spawn_next(db_session, uuid.UUID(task)) is None  # asked again: not doubled


async def test_the_default_approver_is_raghav_until_an_admin_chooses_and_only_marketing_approves(api, db_session):
    raghav = await make_user(db_session, role="marketing_head", email="raghav@beacon.li", name="Raghav")
    _, owner_h = await _marketer(db_session)
    _, admin_h = await _admin(db_session)
    got = (await api.get("/api/v2/tasks/marketing/settings", headers=owner_h)).json()
    assert got["default_approver"]["id"] == str(raghav) and got["chosen"] is False
    assert (await api.put("/api/v2/tasks/marketing/settings", headers=owner_h, json={"default_approver_id": str(raghav)})).status_code == 403
    other = await make_user(db_session, role="marketing_head", name="Sam")
    assert (await api.put("/api/v2/tasks/marketing/settings", headers=admin_h, json={"default_approver_id": str(uuid.uuid4())})).status_code == 422
    chosen = (await api.put("/api/v2/tasks/marketing/settings", headers=admin_h, json={"default_approver_id": str(other)})).json()
    assert chosen["default_approver"]["id"] == str(other) and chosen["chosen"] is True
    sales = {k: v for k, v in admin_h.items() if k.lower() != "x-workspace"}
    assert (await api.post(f"/api/v2/tasks/marketing/{uuid.uuid4()}/approve", headers=sales)).status_code == 403


async def test_a_task_about_an_event_is_found_by_the_events_filter_in_marketing_only(api, db_session):
    from tests.gtm.test_gtm_events_foundation import new_event

    owner, headers = await _marketer(db_session)
    event = await new_event(db_session)
    made = await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Book the booth", "link_type": "event", "link_id": str(event.id)})
    assert made.status_code == 201, made.text
    assert (await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Plain"})).status_code == 201
    found = (await api.get("/api/v2/tasks/queue?scope=mine&status=open&entity_type=event", headers=headers)).json()["items"]
    assert [t["title"] for t in found] == ["Book the booth"]
    sales = {k: v for k, v in headers.items() if k.lower() != "x-workspace"}
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open&entity_type=event", headers=sales)).json()["items"] == []
