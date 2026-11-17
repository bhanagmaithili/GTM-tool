"""Expansion (Marketing, P-13): milestones on customer accounts only, a go-live raises one play card and one task, accept or decline is final and closes the task, the Closed Won sweep is read-only and idempotent, Marketing only."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/expansion"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co", **deal):
    account = await make_account(session, name=name)
    deal_id = await make_deal(session, account, stage="closed_won", **deal)
    return account, deal_id


async def test_a_go_live_on_a_customer_raises_one_play_card_and_a_task_and_only_customers_qualify(api, db_session):
    user, mine = await _marketer(db_session)
    (customer, _), prospect = await _customer(db_session), await make_account(db_session, name="Not Yet Inc")
    assert (await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(prospect), "kind": "go_live", "title": "Live"})).status_code == 422
    assert (await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "renewal", "title": "Renewal"})).status_code == 422  # a renewal needs its date
    assert [a["name"] for a in (await api.get(f"{URL}/customers?q=enc", headers=mine)).json()] == ["Encore Co"]

    made = await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "go_live", "title": "Encore went live"})
    assert made.status_code == 201, made.text
    assert made.json()["happened_on"] is not None and made.json()["play_id"] is not None
    await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "renewal", "title": "Renewal", "due_on": "2027-06-01"})
    plays = (await api.get(f"{URL}/plays", headers=mine)).json()
    assert [(p["status"], p["account"]["name"]) for p in plays] == [("proposed", "Encore Co")]  # the renewal raised none
    task = (await db_session.execute(text("SELECT workspace, status, assigned_to_id FROM tasks WHERE id = :id"), {"id": plays[0]["task_id"]})).one()
    assert (task.workspace, task.status, task.assigned_to_id) == ("marketing", "open", user)


async def test_accepting_or_declining_is_final_needs_a_reason_to_decline_closes_the_task_and_is_logged(api, db_session):
    user, mine = await _marketer(db_session)
    (customer, _) = await _customer(db_session)
    await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "go_live", "title": "Live"})
    play = (await api.get(f"{URL}/plays", headers=mine)).json()[0]

    assert (await api.post(f"{URL}/plays/{play['id']}/decline", headers=mine, json={})).status_code == 422
    done = await api.post(f"{URL}/plays/{play['id']}/accept", headers=mine, json={"note": "Good fit"})
    assert done.status_code == 200 and done.json()["status"] == "accepted" and done.json()["decided_by"]["id"] == str(user)
    assert [e["kind"] for e in done.json()["events"]] == ["created", "created", "accepted"]  # the milestone's, the play's, the decision
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :id"), {"id": play["task_id"]})).scalar() == "completed"
    assert (await api.post(f"{URL}/plays/{play['id']}/decline", headers=mine, json={"note": "x"})).status_code == 409  # final
    assert (await api.get(f"{URL}/plays?status=proposed", headers=mine)).json() == []
    assert (await api.delete(f"{URL}/plays/{play['id']}", headers=mine)).status_code == 405  # nothing is deleted


async def test_a_milestone_change_is_logged_and_nothing_changes_when_nothing_changed(api, db_session):
    _, mine = await _marketer(db_session)
    (customer, _) = await _customer(db_session)
    made = (await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "milestone", "title": "Phase 1"})).json()
    assert made["play_id"] is None
    assert (await api.patch(f"{URL}/milestones/{made['id']}", headers=mine, json={"title": " "})).status_code == 422
    changed = await api.patch(f"{URL}/milestones/{made['id']}", headers=mine, json={"title": "Phase 1 done", "happened_on": "2026-11-01"})
    assert changed.status_code == 200 and changed.json()["title"] == "Phase 1 done"
    n = (await db_session.execute(text("SELECT count(*) FROM expansion_events WHERE subject_id = :id"), {"id": made["id"]})).scalar()
    await api.patch(f"{URL}/milestones/{made['id']}", headers=mine, json={"title": "Phase 1 done"})
    assert (await db_session.execute(text("SELECT count(*) FROM expansion_events WHERE subject_id = :id"), {"id": made["id"]})).scalar() == n == 2


async def test_the_closed_won_sweep_is_idempotent_read_only_for_deals_and_the_switch_is_the_admins(api, db_session):
    _, mine = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    (a, deal_a), (b, _) = await _customer(db_session, "Alpha Co"), await _customer(db_session, "Beta Co")
    await make_deal(db_session, await make_account(db_session, name="Open Co"), stage="demo_done")
    before = (await db_session.execute(text("SELECT id, stage, updated_at FROM deals ORDER BY id"))).all()

    first = (await api.post(f"{URL}/sync", headers=mine)).json()
    assert first == {"customers_seen": 2, "milestones_added": 2, "plays_added": 2}
    assert (await api.post(f"{URL}/sync", headers=mine)).json() == {"customers_seen": 2, "milestones_added": 0, "plays_added": 0}  # once per deal
    assert sorted(m["account"]["name"] for m in (await api.get(f"{URL}/milestones?kind=go_live", headers=mine)).json()) == ["Alpha Co", "Beta Co"]
    assert (await db_session.execute(text("SELECT id, stage, updated_at FROM deals ORDER BY id"))).all() == before  # no deal was touched
    row = (await db_session.execute(text("SELECT source, deal_id FROM expansion_milestones WHERE account_id = :a"), {"a": a})).one()
    assert (row.source, row.deal_id) == ("closed_won", deal_a)

    assert (await api.get(f"{URL}/settings", headers=mine)).json() == {"auto_sync": False}
    assert (await api.put(f"{URL}/settings", headers=mine, json={"auto_sync": True})).status_code == 403
    assert (await api.put(f"{URL}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"auto_sync": True})).json() == {"auto_sync": True}


async def test_a_failed_look_at_deals_in_the_daily_task_never_raises(db_session, monkeypatch):
    from app.tasks import expansion_sync
    from gtm.modules.expansion import service

    async def boom(*_a, **_k):
        raise RuntimeError("deals unreachable")

    monkeypatch.setattr(service, "sync", boom)
    monkeypatch.setattr(service, "settings", lambda s: _on())
    assert await _tick_with(db_session, expansion_sync) == {"error": True}


async def _on():
    from types import SimpleNamespace

    return SimpleNamespace(auto_sync=True)


async def _tick_with(session, module):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def fake():
        yield session

    import app.database as database

    original, database.task_session = database.task_session, fake
    try:
        return await module._tick()
    finally:
        database.task_session = original


async def test_nobody_outside_marketing_can_read_or_touch_expansion_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    (customer, _) = await _customer(db_session)
    made = (await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "go_live", "title": "Live"})).json()
    play = made["play_id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(f"{URL}/customers", headers=headers), await api.get(f"{URL}/milestones", headers=headers),
                await api.post(f"{URL}/milestones", headers=headers, json={"account_id": str(customer), "kind": "go_live", "title": "x"}),
                await api.patch(f"{URL}/milestones/{made['id']}", headers=headers, json={"title": "y"}), await api.get(f"{URL}/plays", headers=headers),
                await api.get(f"{URL}/plays/{play}", headers=headers), await api.post(f"{URL}/plays/{play}/accept", headers=headers, json={}),
                await api.post(f"{URL}/plays/{play}/decline", headers=headers, json={"note": "x"}), await api.post(f"{URL}/sync", headers=headers),
                await api.get(f"{URL}/settings", headers=headers), await api.put(f"{URL}/settings", headers=headers, json={"auto_sync": True}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 11, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    assert (await api.get(f"{URL}/plays/{play}", headers=mine)).json()["status"] == "proposed"  # untouched
