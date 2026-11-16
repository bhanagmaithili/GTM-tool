"""Tasks: a record's list, your queue (yours, what you handed over, the team's) and one task with its notes."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.clock import local_day
from gtm.platform.config import get_settings
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


async def _task(session, title, **columns):
    now = utc_now_naive()
    return await insert_row(session, "tasks", title=title, created_at=now, updated_at=now, **columns)


async def test_a_records_tasks_are_open_by_due_date_then_closed_without_auto_generated_ones(api, db_session):
    rep = await make_user(db_session, role="ae")
    deal = await make_deal(db_session, await make_account(db_session, name="Task Co"))
    now = utc_now_naive()
    on_deal = {"entity_type": "deal", "entity_id": deal}
    later = await _task(db_session, "Later", due_at=now + timedelta(days=3), assigned_to_id=rep, **on_deal)
    sooner = await _task(db_session, "Sooner", due_at=now + timedelta(days=1), **on_deal)
    await _task(db_session, "Auto-generated", due_at=now, task_type="system", **on_deal)
    undated = await _task(db_session, "Undated", **on_deal)
    done = await _task(db_session, "Done", status="completed", completed_at=now, **on_deal)

    rows = (await api.get(f"/api/v2/tasks?entity_type=deal&entity_id={deal}", headers=bearer(token_for(rep, "ae")))).json()

    assert [row["id"] for row in rows] == [str(sooner), str(later), str(undated), str(done)]
    assert rows[1]["kind"] == "task" and rows[1]["assignee"]["id"] == str(rep)
    assert rows[1]["record"] == {"type": "deal", "id": str(deal), "name": "Acme - Beacon", "subtitle": "Task Co"}


async def test_the_queue_is_mine_what_i_handed_over_or_the_teams_with_counts_by_when_its_due(api, db_session):
    me, other = await make_user(db_session, role="sdr"), await make_user(db_session, role="ae")
    prospect = await make_prospect(db_session, await make_account(db_session, name="Queue Co"), first_name="Ada", last_name="Quinn", phone="+15550100")
    day = local_day("UTC")
    about = {"entity_type": "contact", "entity_id": prospect}
    overdue = await _task(db_session, "Overdue", due_at=day.now - timedelta(hours=2), assigned_to_id=me, **about)
    tonight = await _task(db_session, "Tonight", due_at=day.now + (day.end - day.now) / 2, assigned_to_id=me, **about)
    upcoming = await _task(db_session, "Next week", due_at=day.now + timedelta(days=8), assigned_to_id=me, **about)
    undated = await _task(db_session, "Someday", assigned_to_id=me, **about)
    await _task(db_session, "Finished", assigned_to_id=me, status="completed", completed_at=day.now, **about)
    await _task(db_session, "Auto-generated", assigned_to_id=me, task_type="system", due_at=day.now, **about)
    handed = await _task(db_session, "Handed over", assigned_to_id=other, created_by_id=me, **about)
    theirs = await _task(db_session, "Theirs", assigned_to_id=other, created_by_id=other, **about)
    token = bearer(token_for(me, "sdr"))

    async def queue(query: str) -> dict:
        return (await api.get(f"/api/v2/tasks/queue?tz=UTC&{query}", headers=token)).json()

    mine = await queue("scope=mine")
    assert [item["id"] for item in mine["items"]] == [str(overdue), str(tonight), str(upcoming), str(undated)]
    assert mine["counts"] == {"open": 4, "overdue": 1, "today": 1, "upcoming": 1, "no_date": 1, "done": 1, "needs_approval": 0}
    assert mine["items"][0]["prospect"]["phone"] == "+15550100" and mine["items"][0]["record"]["subtitle"] == "Queue Co"
    assert [item["id"] for item in (await queue("scope=delegated"))["items"]] == [str(handed)]
    assert {str(handed), str(theirs), str(overdue)} <= {item["id"] for item in (await queue("scope=team"))["items"]}
    assert {item["id"] for item in (await queue(f"scope=team&assignee={other}"))["items"]} == {str(handed), str(theirs)}
    assert [item["title"] for item in (await queue("scope=mine&q=tonight"))["items"]] == ["Tonight"]
    assert [item["title"] for item in (await queue("scope=mine&q=quinn"))["items"]] == ["Overdue", "Tonight", "Next week", "Someday"]
    assert [item["title"] for item in (await queue("scope=mine&status=done"))["items"]] == ["Finished"]


async def test_the_kind_filter_splits_sequence_steps_from_tasks(api, db_session):
    me = await make_user(db_session, role="sdr")
    prospect = await make_prospect(db_session, None, first_name="Bo")
    now = utc_now_naive()
    sequence = await insert_row(db_session, "sequences", name="Outbound", shared=True, owner_id=me, created_at=now, updated_at=now)
    # "Step 2 of 2" counts the steps of the version the person is on, not a later draft's.
    version = await insert_row(db_session, "sequence_versions", sequence_id=sequence, number=1, status="published", created_at=now)
    draft = await insert_row(db_session, "sequence_versions", sequence_id=sequence, number=2, status="draft", created_at=now)
    steps = [await insert_row(db_session, "sequence_steps", sequence_id=sequence, version_id=version, order=index, type=kind, delay_minutes=0)
             for index, kind in enumerate(("email", "call"))]  # fmt: skip
    for index in range(3):
        await insert_row(db_session, "sequence_steps", sequence_id=sequence, version_id=draft, order=index, type="task", delay_minutes=0)
    about = {"entity_type": "contact", "entity_id": prospect, "assigned_to_id": me}
    step = await _task(db_session, "Call Bo", source="cadence", step_id=steps[1], due_at=now - timedelta(minutes=5), **about)
    todo = await _task(db_session, "Send the deck", due_at=now + timedelta(days=2), **about)
    await _task(db_session, "Auto-generated", task_type="system", due_at=now - timedelta(hours=1), **about)
    token = bearer(token_for(me, "sdr"))

    steps_only = (await api.get("/api/v2/tasks/queue?tz=UTC&kind=sequence", headers=token)).json()["items"]
    assert [item["id"] for item in steps_only] == [str(step)] and steps_only[0]["kind"] == "sequence"
    assert {k: steps_only[0]["step"][k] for k in ("sequence_name", "number", "total", "type")} == {"sequence_name": "Outbound", "number": 2, "total": 2, "type": "call"}
    assert [item["id"] for item in (await api.get("/api/v2/tasks/queue?tz=UTC&kind=task", headers=token)).json()["items"]] == [str(todo)]


async def test_a_task_comes_with_its_notes_and_who_may_change_or_delete_it(api, db_session):
    creator, assignee, bystander, admin = [await make_user(db_session, role=role) for role in ("ae", "sdr", "sdr", "admin")]
    deal = await make_deal(db_session, None)
    task = await _task(db_session, "Prep the demo", entity_type="deal", entity_id=deal, assigned_to_id=assignee, created_by_id=creator)
    now = utc_now_naive()
    await insert_row(db_session, "task_comments", task_id=task, body="Asked IT for the sandbox", created_by_id=assignee, created_at=now - timedelta(minutes=5))
    await insert_row(db_session, "task_comments", task_id=task, body="Sandbox is ready", created_by_id=creator, created_at=now)

    async def detail(user, role, **claims) -> dict:
        return (await api.get(f"/api/v2/tasks/{task}", headers=bearer(token_for(user, role, **claims)))).json()

    seen = await detail(assignee, "sdr")
    assert [c["body"] for c in seen["comments"]] == ["Asked IT for the sandbox", "Sandbox is ready"]
    assert seen["comments"][0]["author"]["id"] == str(assignee) and seen["comment_count"] == 2
    allowed = {"assignee": (True, False), "creator": (True, True), "bystander": (False, False), "admin": (True, True), "viewing as": (False, False)}
    for who, (user, role, claims) in {
        "assignee": (assignee, "sdr", {}), "creator": (creator, "ae", {}), "bystander": (bystander, "sdr", {}),
        "admin": (admin, "admin", {}), "viewing as": (assignee, "sdr", {"impersonated_by": admin}),
    }.items():  # fmt: skip
        flags = await detail(user, role, **claims)
        assert (flags["can_manage"], flags["can_delete"]) == allowed[who], who
    missing = await api.get(f"/api/v2/tasks/{deal}", headers=bearer(token_for(assignee, "sdr")))
    assert missing.status_code == 404


async def test_auto_generated_tasks_come_back_as_suggestions_when_they_are_switched_on(api, db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "enable_system_tasks", True)
    me = await make_user(db_session, role="ae")
    deal = await make_deal(db_session, None)
    suggested = await _task(db_session, "Add a champion", task_type="system", source="ai_emitter", recommended_action="add_contact", entity_type="deal", entity_id=deal, assigned_to_id=me)

    items = (await api.get("/api/v2/tasks/queue?tz=UTC&kind=suggested", headers=bearer(token_for(me, "ae")))).json()["items"]

    assert [(item["id"], item["kind"], item["recommended_action"]) for item in items] == [(str(suggested), "suggested", "add_contact")]


async def test_what_the_agents_and_the_migration_leave_for_a_person_lists_as_a_task_and_old_auto_generated_ones_stay_hidden(api, db_session):
    me = await make_user(db_session, role="ae")
    deal = await make_deal(db_session, None)
    prospect = await make_prospect(db_session, await make_account(db_session, name="Left Co", assigned_to_id=me))
    now = utc_now_naive()
    left = {"task_type": "system", "source": "outreach", "assigned_to_id": me, "due_at": now}
    promised = await _task(db_session, "Send the ROI", recommended_action="deal_commitment", entity_type="deal", entity_id=deal, **left)
    personally = await _task(db_session, "Follow up personally: Ada", recommended_action="follow_up_personally", entity_type="contact", entity_id=prospect, **left)
    await _task(db_session, "Start campaign for Left Co", recommended_action="start_campaign", entity_type="contact", entity_id=prospect, **left)
    revisit = await _task(db_session, "Revisit a row with no account", recommended_action="revisit_agency_account", entity_type="sourcing_account", entity_id=prospect, **left)
    await _task(db_session, "Add a champion", task_type="system", source="ai_emitter", recommended_action="add_contact", entity_type="deal", entity_id=deal, assigned_to_id=me, due_at=now)
    token = bearer(token_for(me, "ae"))

    items = (await api.get("/api/v2/tasks/queue?tz=UTC", headers=token)).json()["items"]
    tasks_only = (await api.get("/api/v2/tasks/queue?tz=UTC&kind=task", headers=token)).json()["items"]
    on_deal = (await api.get(f"/api/v2/tasks?entity_type=deal&entity_id={deal}", headers=token)).json()
    day = (await api.get("/api/v2/my-day?tz=UTC", headers=token)).json()

    wanted = {str(promised), str(personally), str(revisit)}
    assert {item["id"] for item in items} == wanted and {item["id"] for item in tasks_only} == wanted
    assert {item["kind"] for item in items} == {"task"} and {item["recommended_action"] for item in items} == {"deal_commitment", "follow_up_personally", "revisit_agency_account"}
    assert [row["id"] for row in on_deal] == [str(promised)]
    assert {task["id"] for task in day["tasks"]} == wanted
    assert next(item for item in items if item["id"] == str(revisit))["record"] is None
    assert (await api.get("/api/v2/my-day/count?tz=UTC", headers=token)).json()["due_now"] == 3
