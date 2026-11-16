"""Marketing's own tasks: stand-alone, filed under an admin-edited program, listed only in the Marketing workspace; event tasks follow their marketing owner there."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import text

from gtm.modules.events import checklist, config
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_events_foundation import NOW, new_event

MARKETING = {workspace.HEADER: "marketing"}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _programs(session, *values):
    options = ",".join('{"value": "%s", "label": "%s"}' % (v, v.upper()) for v in values)
    await session.execute(text("INSERT INTO picklists (entity, field, options, updated_at) VALUES ('task', 'marketing_program', CAST(:o AS jsonb), now())"), {"o": f"[{options}]"})


async def test_a_standalone_task_is_listed_in_marketing_with_its_program_and_nowhere_else(api, db_session):
    user, headers = await _marketer(db_session)
    await _programs(db_session, "abm", "content")
    assert [p["value"] for p in (await api.get("/api/v2/tasks/programs", headers=headers)).json()] == ["abm", "content"]

    made = await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Encore artwork to supplier", "program": "abm", "due_at": "2026-11-20T09:00:00Z"})
    assert made.status_code == 201, made.text
    assert made.json()["program"] == "abm" and made.json()["record"] is None and made.json()["assignee"]["id"] == str(user)

    mine = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=headers)).json()["items"]
    assert [t["title"] for t in mine] == ["Encore artwork to supplier"]
    sales = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=bearer(token_for(user, "marketing")))).json()["items"]
    assert sales == []  # a Sales list never shows it


async def test_a_task_may_link_to_an_account_and_a_wrong_program_or_workspace_is_refused(api, db_session):
    _, headers = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    linked = await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Send deck", "link_type": "company", "link_id": str(account)})
    assert linked.status_code == 201 and linked.json()["record"]["name"] == "Encore Co"
    assert (await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "x", "program": "nope"})).status_code == 422
    assert (await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "x", "link_type": "company"})).status_code == 422
    sales_headers = {k: v for k, v in headers.items() if k != workspace.HEADER}
    assert (await api.post("/api/v2/tasks/marketing", headers=sales_headers, json={"title": "x"})).status_code == 403


async def test_the_classic_task_endpoints_accept_event_and_marketing_tasks_as_having_no_page_to_hide(db_session):
    from app.api.v1.endpoints.tasks import _visible_entity_or_raise

    for kind in ("event", "marketing"):
        assert await _visible_entity_or_raise(db_session, None, kind, uuid.uuid4()) is None  # complete, move and comment don't need a record


async def test_an_event_task_carries_its_owners_workspace(db_session):
    admin = await make_user(db_session, role="admin")
    marketer, rep = await make_user(db_session, role="marketing"), await make_user(db_session, role="ae")
    event = await new_event(db_session, admin)
    await config.save(db_session, admin, approval_chain=None, tasks_enabled=True, now=NOW)
    made = {}
    for who, label in ((marketer, "Artwork"), (admin, "Booth"), (rep, "Rep brief")):
        item = await checklist.add(db_session, event, stage="Confirmed", label=label, group=None, required=False, owner_id=who, due_date=date(2026, 11, 20), now=NOW)
        made[label] = checklist.task_key(item.id)
    found = {r.system_key: r.workspace for r in (await db_session.execute(text("SELECT system_key, workspace FROM tasks WHERE entity_type = 'event'"))).all()}
    assert found[made["Artwork"]] == "marketing"  # a marketing person
    assert found[made["Booth"]] == "marketing"  # an admin holds the Marketing workspace too
    assert found[made["Rep brief"]] == event.workspace == "sales"  # a rep keeps Sales: no change for reps


async def test_a_marketing_owners_event_task_shows_in_their_marketing_tasks_and_not_in_sales(api, db_session):
    admin = await make_user(db_session, role="admin")
    user, headers = await _marketer(db_session)
    event = await new_event(db_session, admin)
    await config.save(db_session, admin, approval_chain=None, tasks_enabled=True, now=NOW)
    await checklist.add(db_session, event, stage="Confirmed", label="Artwork to supplier", group=None, required=False, owner_id=user, due_date=date(2026, 11, 20), now=NOW)
    await db_session.commit()
    mine = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=headers)).json()["items"]
    assert [t["title"] for t in mine] == [f"{event.name}: Artwork to supplier"]
    assert (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=bearer(token_for(user, "marketing")))).json()["items"] == []


async def _programs_with_channels(session):
    options = '[{"value": "Be found", "label": "Be found", "items": ["Blog articles", "Pillar pages"]}, {"value": "Be there", "label": "Be there", "items": []}]'
    await session.execute(text("INSERT INTO picklists (entity, field, options, updated_at) VALUES ('task', 'marketing_program', CAST(:o AS jsonb), now())"), {"o": options})


async def test_a_task_carries_program_channel_approver_done_when_and_recurrence(api, db_session):
    user, headers = await _marketer(db_session)
    raghav = await make_user(db_session, role="marketing_head", name="Raghav")
    await _programs_with_channels(db_session)
    listed = (await api.get("/api/v2/tasks/programs", headers=headers)).json()
    assert listed[0] == {"value": "Be found", "label": "Be found", "channels": ["Blog articles", "Pillar pages"]}

    body = {"title": "Publish the payroll pillar page", "program": "Be found", "channel": "Pillar pages", "approver_id": str(raghav), "done_when": "Page live and indexed", "recurrence": "monthly"}
    made = await api.post("/api/v2/tasks/marketing", headers=headers, json=body)
    assert made.status_code == 201, made.text
    item = made.json()
    assert (item["program"], item["channel"], item["done_when"], item["recurrence"]) == ("Be found", "Pillar pages", "Page live and indexed", "monthly")
    assert item["approver"]["id"] == str(raghav) and item["approver"]["name"] == "Raghav"
    row = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=headers)).json()["items"][0]
    assert row["channel"] == "Pillar pages" and row["approver"]["name"] == "Raghav"

    for bad in ({"channel": "Pillar pages"}, {"program": "Be found", "channel": "Podcast"}, {"program": "Be found", "approver_id": str(uuid.uuid4())}, {"recurrence": "daily"}):
        assert (await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "x", **bad})).status_code in (404, 422), bad
    assert (await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Free channel", "program": "Be there", "channel": "Anything"})).status_code == 201  # a program with no channels set takes none checked


async def test_the_plan_fields_can_be_changed_and_cleared_by_the_owner_an_admin_and_nobody_else(api, db_session):
    user, headers = await _marketer(db_session)
    other, other_headers = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    await _programs_with_channels(db_session)
    task = (await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Draft the roundup", "program": "Be found", "channel": "Blog articles", "done_when": "Sent"})).json()["id"]

    changed = await api.patch(f"/api/v2/tasks/marketing/{task}", headers=headers, json={"channel": "Pillar pages", "recurrence": "weekly", "done_when": ""})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["channel"], changed.json()["recurrence"], changed.json()["done_when"]) == ("Pillar pages", "weekly", None)
    moved = await api.patch(f"/api/v2/tasks/marketing/{task}", headers=headers, json={"program": "Be there"})
    assert (moved.json()["program"], moved.json()["channel"]) == ("Be there", None)  # a new program drops the old program's channel
    assert (await api.patch(f"/api/v2/tasks/marketing/{task}", headers=headers, json={"program": "Be found", "channel": "Podcast"})).status_code == 422
    assert (await api.patch(f"/api/v2/tasks/marketing/{task}", headers=other_headers, json={"title": "Mine now"})).status_code == 403
    assert (await api.patch(f"/api/v2/tasks/marketing/{task}", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"title": "Draft the weekly roundup"})).status_code == 200
    assert (await api.patch(f"/api/v2/tasks/marketing/{uuid.uuid4()}", headers=headers, json={"title": "x"})).status_code == 404


async def test_the_team_view_narrowed_to_one_person_loads_in_marketing_without_a_422(api, db_session):
    user, headers = await _marketer(db_session)
    other, _ = await _marketer(db_session)
    await _programs(db_session, "abm")
    await api.post("/api/v2/tasks/marketing", headers=headers, json={"title": "Encore artwork", "program": "abm", "assignee_id": str(other)})
    head, head_headers = await _marketer(db_session, role="marketing_head")
    admin = await make_user(db_session, role="admin")
    for who in (headers, head_headers, {**bearer(token_for(admin, "admin")), **MARKETING}, bearer(token_for(admin, "admin"))):
        got = await api.get(f"/api/v2/tasks/queue?scope=team&status=open&tz=Asia/Kolkata&assignee={other}", headers=who)
        assert got.status_code == 200, got.text
    for query in (f"scope=team&status=open&tz=Asia/Kolkata&assignee={other}", f"scope=team&status=open&tz=Asia/Kolkata&assignee={other}&kind=task&entity_type=event&q=art", f"scope=team&status=done&limit=100&tz=Asia/Kolkata&assignee={user}"):
        got = await api.get(f"/api/v2/tasks/queue?{query}", headers=headers)
        assert got.status_code == 200, got.text
