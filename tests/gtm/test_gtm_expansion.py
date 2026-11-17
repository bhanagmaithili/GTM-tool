"""Expansion (Marketing, P-13): milestones on customer accounts only, a go-live raises one play card and one task, accept or decline is final and closes the task, the Closed Won sweep is read-only and idempotent, Marketing only."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/expansion"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co", owner=None, **deal):
    account = await make_account(session, name=name, assigned_to_id=owner)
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
    (customer, _) = await _customer(db_session, owner=await make_user(db_session, role="ae"))
    await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "go_live", "title": "Live"})
    play = (await api.get(f"{URL}/plays", headers=mine)).json()[0]

    assert (await api.post(f"{URL}/plays/{play['id']}/decline", headers=mine, json={})).status_code == 422
    done = await api.post(f"{URL}/plays/{play['id']}/accept", headers=mine, json={"note": "Good fit"})
    assert done.status_code == 200 and done.json()["status"] == "accepted" and done.json()["decided_by"]["id"] == str(user)
    assert [e["kind"] for e in done.json()["events"]] == ["created", "created", "accepted", "handed_off"]  # the milestone's, the play's, the decision, the hand-off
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

    assert (await api.get(f"{URL}/settings", headers=mine)).json() == {"auto_sync": False, "daily_check": False}
    assert (await api.put(f"{URL}/settings", headers=mine, json={"auto_sync": True})).status_code == 403
    assert (await api.put(f"{URL}/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"auto_sync": True})).json() == {"auto_sync": True, "daily_check": False}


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


async def test_accepting_hands_the_customer_to_its_ae_a_deal_and_a_draft_and_sends_nothing(api, db_session):
    ae = await make_user(db_session, role="ae", name="Ada Owner")
    _, mine = await _marketer(db_session)
    customer, _ = await _customer(db_session, "Handoff Co", owner=ae)
    await make_prospect(db_session, customer, email="pat@handoff.example", first_name="Pat")
    await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "go_live", "title": "Live"})
    play = (await api.get(f"{URL}/plays", headers=mine)).json()[0]
    assert play["handed_to"] is None and play["handed_on"] is None and play["deal_id"] is None  # nothing new until it is accepted

    done = (await api.post(f"{URL}/plays/{play['id']}/accept", headers=mine, json={})).json()
    assert done["deal_id"] and done["draft_id"] and done["status"] == "accepted"
    assert done["handed_to"]["name"] == "Ada Owner" and done["handed_on"]  # the card can say who got it and when
    again = (await api.get(f"{URL}/plays/{play['id']}", headers=mine)).json()
    assert (again["deal_id"], again["draft_id"], again["handed_to"]["id"]) == (done["deal_id"], done["draft_id"], str(ae))
    assert (await api.get(f"{URL}/plays", headers=mine)).json()[0]["handed_to"]["name"] == "Ada Owner"  # the list carries it too
    deal = (await db_session.execute(text("SELECT name, workspace, assigned_to_id, company_id, tags FROM deals WHERE id = :id"), {"id": done["deal_id"]})).one()
    assert (deal.name, deal.workspace, deal.assigned_to_id, deal.company_id, deal.tags) == ("Handoff Co - Expansion", "sales", ae, customer, ["expansion"])
    draft = (await db_session.execute(text("SELECT deal_id, sender_id, status, to_emails, prompt_key, sent_at FROM deal_cycle_drafts WHERE id = :id"), {"id": done["draft_id"]})).one()
    assert (draft.deal_id, draft.sender_id, draft.status, draft.to_emails, draft.prompt_key, draft.sent_at) == (uuid.UUID(done["deal_id"]), ae, "draft", ["pat@handoff.example"], "expansion_play", None)
    assert (await db_session.execute(text("SELECT count(*) FROM deal_cycle_drafts WHERE status <> 'draft'"))).scalar() == 0  # nothing was approved or sent


async def test_a_customer_with_no_ae_cannot_be_accepted_and_the_card_stays_open(api, db_session):
    _, mine = await _marketer(db_session)
    customer, _ = await _customer(db_session, "Orphan Co")
    await api.post(f"{URL}/milestones", headers=mine, json={"account_id": str(customer), "kind": "go_live", "title": "Live"})
    play = (await api.get(f"{URL}/plays", headers=mine)).json()[0]
    assert (await api.post(f"{URL}/plays/{play['id']}/accept", headers=mine, json={})).status_code == 422
    assert (await api.get(f"{URL}/plays/{play['id']}", headers=mine)).json()["status"] == "proposed"
    assert (await db_session.execute(text("SELECT count(*) FROM deals WHERE name = 'Orphan Co - Expansion'"))).scalar() == 0


async def _milestone(db, account, kind, **fields):
    from gtm.modules.expansion.models import ExpansionMilestoneRecord

    row = ExpansionMilestoneRecord(id=uuid.uuid4(), account_id=account, kind=kind, title=f"{kind}", source="roster", **fields)
    db.add(row)
    await db.commit()
    return row


async def test_the_daily_check_raises_a_card_only_for_a_moment_that_just_arrived_once_and_one_at_a_time(db_session):
    from gtm.modules.expansion import triggers

    fresh, _ = await _customer(db_session, "Fresh Co")
    old, _ = await _customer(db_session, "Old Co")
    renew, _ = await _customer(db_session, "Renew Co")
    await _milestone(db_session, fresh, "go_live", happened_on=date(2026, 8, 20))  # 90 days is 18 Nov
    await _milestone(db_session, old, "go_live", happened_on=date(2025, 1, 1))  # every moment is long past: history never floods the board
    await _milestone(db_session, renew, "renewal", due_on=date(2027, 2, 16))  # 90 days ahead is 18 Nov
    today = date(2026, 11, 19)

    assert await triggers.check(db_session, today) == (3, 2)
    assert await triggers.check(db_session, today) == (3, 0)  # once per moment, and a card is still waiting on each customer
    titles = sorted((await db_session.execute(text("SELECT title FROM expansion_plays"))).scalars().all())
    assert titles == ["Expand Fresh Co: 90 days after go-live", "Expand Renew Co: renews on 16 Feb 2027"]


async def test_a_declined_customer_is_left_alone_for_ninety_days_and_a_non_customer_never_gets_a_card(db_session):
    from gtm.modules.expansion import triggers

    declined, _ = await _customer(db_session, "Declined Co")
    prospect = await make_account(db_session, name="Not A Customer")
    await _milestone(db_session, declined, "go_live", happened_on=date(2026, 8, 20))
    await _milestone(db_session, prospect, "go_live", happened_on=date(2026, 8, 20))
    await triggers.check(db_session, date(2026, 11, 19))
    await db_session.execute(text("UPDATE expansion_plays SET status = 'declined', decided_on = :d"), {"d": date(2026, 11, 20)})
    await db_session.commit()
    assert await triggers.check(db_session, date(2026, 11, 20)) == (2, 0)  # the 90-day card is already made; nothing new inside the cool-off
    assert (await db_session.execute(text("SELECT count(*) FROM expansion_plays"))).scalar() == 1  # and the prospect got none


async def test_the_daily_check_task_does_nothing_while_its_switch_is_off(db_session):
    from app.tasks import expansion_sync

    fresh, _ = await _customer(db_session, "Switch Co")
    await _milestone(db_session, fresh, "go_live", happened_on=date.today() - timedelta(days=90))
    assert await _check_with(db_session, expansion_sync) == {"skipped": "switch off"}
    assert (await db_session.execute(text("SELECT count(*) FROM expansion_plays"))).scalar() == 0
    await db_session.execute(text("INSERT INTO expansion_settings (id, auto_sync, daily_check) VALUES (1, false, true) ON CONFLICT (id) DO UPDATE SET daily_check = true"))
    await db_session.commit()
    result = await _check_with(db_session, expansion_sync)
    assert result["plays_added"] == 1 and result["slot"] == "marketing.advocacy.expansion"


async def _check_with(session, module):
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def fake():
        yield session

    import app.database as database

    original, database.task_session = database.task_session, fake
    try:
        return await module._check()
    finally:
        database.task_session = original


async def test_the_roster_load_says_what_it_would_do_and_writes_nothing_until_applied(db_session):
    from gtm.modules.expansion import roster

    ok, _ = await _customer(db_session, "Roster Co")
    prospect = await make_account(db_session, name="Prospect Co")
    text_in = "account,go_live,renewal\nRoster Co,2026-03-01,2027-03-01\nProspect Co,2026-03-01,\nGhost Co,2026-03-01,\nRoster Co,bad,\nRoster Co,,\n"
    rows = roster.parse(text_in)
    dry = await roster.load(db_session, rows)
    assert [r.result for r in dry] == ["added", "not a customer", "no account", "bad date", "no date"]
    assert (await db_session.execute(text("SELECT count(*) FROM expansion_milestones"))).scalar() == 0  # a dry run writes nothing
    await roster.load(db_session, rows, apply=True)
    await db_session.commit()
    got = (await db_session.execute(text("SELECT kind, source FROM expansion_milestones WHERE account_id = :a ORDER BY kind"), {"a": ok})).all()
    assert [(k, s) for k, s in got] == [("go_live", "roster"), ("renewal", "roster")]
    assert (await db_session.execute(text("SELECT count(*) FROM expansion_plays"))).scalar() == 0  # a roster load raises no card by itself
    assert [r.result for r in await roster.load(db_session, rows[:1], apply=True)] == ["exists"]  # and loading twice adds nothing


async def test_a_second_accept_while_an_expansion_deal_is_open_is_refused_and_a_won_expansion_deal_raises_no_new_card(api, db_session):
    import pytest
    from sqlalchemy import select

    from gtm.modules.deals.models import DealRecord
    from gtm.modules.expansion import handoff, service
    from gtm.modules.expansion.models import ExpansionMilestoneRecord as Milestone
    from gtm.modules.expansion.models import ExpansionPlayRecord as Play
    from gtm.platform.errors import Conflict

    ae = await make_user(db_session, role="ae")
    account, _ = await _customer(db_session, "Twice Co", ae)
    expansion_id = await make_deal(db_session, account, name="Twice Co - Expansion", stage="discovery", assigned_to_id=ae, tags=["expansion"])
    expansion = await db_session.get(DealRecord, expansion_id)
    milestone = Milestone(id=uuid.uuid4(), account_id=account, kind="go_live", title="Twice Co went live", happened_on=date.today(), source="manual")
    db_session.add(milestone)
    await db_session.flush()
    play = Play(id=uuid.uuid4(), account_id=account, milestone_id=milestone.id, title="second", status="accepted")
    db_session.add(play)
    await db_session.flush()
    with pytest.raises(Conflict, match="open expansion deal"):
        await handoff.open_expansion(db_session, play, type("A", (), {"user_id": ae, "name": "Ann"})())
    expansion.stage = "closed_won"  # the rep wins it
    await db_session.flush()
    await service.sync(db_session, None)
    assert expansion.id not in {m.deal_id for m in (await db_session.scalars(select(Milestone))).all()}  # a won expansion deal is not a new go-live


async def test_the_hand_over_email_is_never_addressed_to_a_test_lead(db_session):
    from gtm.modules.expansion import handoff

    account, _ = await _customer(db_session, "Real Co")
    await make_prospect(db_session, account, first_name="Aaron", last_name="Test", email="aaron.test@real.example", lead_origin="marketing_test")
    await make_prospect(db_session, account, first_name="Ben", last_name="Marked", email="marketing+zztest-real@beacon.li")
    chosen = await make_prospect(db_session, account, first_name="Zoe", last_name="Real", email="zoe@real.example")
    person = await handoff._contact(db_session, account)
    assert person is not None and person.id == chosen  # the first two sort first but are test leads: skipped
    only_tests, _ = await _customer(db_session, "Tests Only Co")
    await make_prospect(db_session, only_tests, email="marketing+zztest-only@beacon.li")
    assert await handoff._contact(db_session, only_tests) is None  # no recipient rather than a test lead
