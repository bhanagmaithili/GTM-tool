"""Event tasks fall due at the END of their due day in the owner's zone (India's by default), and an event's page lists tasks of every workspace."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.events import checklist, config
from gtm.modules.outreach.system_tasks import tasks as task_table
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_foundation import NOW, new_event

DUE = date(2026, 11, 20)


async def one_item(session, owner):
    event = await new_event(session, owner)
    item = await checklist.add(session, event, stage="Confirmed", label="Artwork", group=None, required=False, owner_id=owner, due_date=DUE, now=NOW)
    return event, item


async def test_the_due_time_is_the_end_of_the_due_day_in_the_owners_zone(db_session):
    owner = await make_user(db_session, role="admin")
    assert await checklist.due_at_for(db_session, owner, DUE) == datetime(2026, 11, 20, 18, 29, 59)  # no zone set: India's
    await db_session.execute(text("UPDATE users SET work_timezone = 'America/Los_Angeles' WHERE id = :id"), {"id": owner})
    assert await checklist.due_at_for(db_session, owner, DUE) == datetime(2026, 11, 21, 7, 59, 59)  # 23:59:59 PST


async def test_the_next_sweep_moves_an_old_midnight_task_to_the_end_of_the_day_and_a_ticked_one_stays_closed(db_session):
    owner = await make_user(db_session, role="admin")
    event, item = await one_item(db_session, owner)
    await config.save(db_session, owner, approval_chain=None, tasks_enabled=True, now=NOW)
    key = checklist.task_key(item.id)
    await db_session.execute(text("UPDATE tasks SET due_at = :d WHERE system_key = :k"), {"d": datetime(2026, 11, 20), "k": key})  # made the old way
    await checklist.sync_tasks(db_session, event, NOW)
    assert await db_session.scalar(select(task_table.c.due_at).where(task_table.c.system_key == key)) == datetime(2026, 11, 20, 18, 29, 59)
    await db_session.execute(text("UPDATE tasks SET status = 'completed', completed_at = :n, due_at = :d WHERE system_key = :k"), {"n": NOW, "d": datetime(2026, 11, 20), "k": key})  # ticked while it was midnight
    await checklist.sync_tasks(db_session, event, NOW)
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE system_key = :k AND status = 'open'"), {"k": key})).scalar() == 0  # not brought back


async def test_an_events_page_lists_its_tasks_whichever_workspace_they_belong_to(api, db_session):
    rep = await make_user(db_session, role="ae")
    owner = await make_user(db_session, role="marketing")
    event, _ = await one_item(db_session, owner)
    await db_session.execute(task_table.insert().values(
        id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title="Encore: Artwork", status="open", priority="medium", source=checklist.TASK_SOURCE, system_key="task:x",
        due_at=datetime(2026, 11, 20, 18, 29, 59), assigned_to_id=owner, created_at=NOW, updated_at=NOW, workspace="marketing"))
    await db_session.commit()
    out = (await api.get(f"/api/v2/tasks?entity_type=event&entity_id={event.id}", headers=bearer(token_for(rep, "ae")))).json()
    assert [t["title"] for t in out] == ["Encore: Artwork"]


async def test_the_deliverables_list_reads_the_due_day_in_the_owners_zone(db_session):
    from gtm.modules.events import deliverables

    owner = await make_user(db_session, role="admin")
    await db_session.execute(text("UPDATE users SET work_timezone = 'America/Los_Angeles' WHERE id = :id"), {"id": owner})
    event, item = await one_item(db_session, owner)
    await config.save(db_session, owner, approval_chain=None, tasks_enabled=True, now=NOW)  # 23:59:59 PST on the 20th is the 21st in UTC
    out = await deliverables.build(db_session, owner, DUE, "marketing")
    assert [(r.due, r.task_id is not None) for r in out.due_today] == [(DUE, True)] and out.overdue == []


async def test_the_event_task_list_stays_closed_to_a_partner_workspace_viewer_and_open_to_marketing_and_sales(api, db_session):
    owner = await make_user(db_session, role="marketing")
    event, _ = await one_item(db_session, owner)
    await db_session.execute(task_table.insert().values(
        id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title="Encore: Artwork", status="open", priority="medium", source=checklist.TASK_SOURCE, system_key="task:y",
        due_at=datetime(2026, 11, 20, 18, 29, 59), assigned_to_id=owner, created_at=NOW, updated_at=NOW, workspace="marketing"))
    partner = await make_user(db_session, role="ae")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": partner})
    marketer = await make_user(db_session, role="marketing")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": marketer})
    finance = await make_user(db_session, role="finance")
    await db_session.commit()
    url = f"/api/v2/tasks?entity_type=event&entity_id={event.id}"

    async def titles(who, role, **extra):
        out = await api.get(url, headers={**bearer(token_for(who, role)), **extra})
        return out.status_code, ([t["title"] for t in out.json()] if out.status_code == 200 else [])

    code, seen = await titles(partner, "ae", **{"X-Workspace": "partner"})
    assert code in (200, 403) and seen == []  # a partner-workspace viewer who knows the id gets nothing
    code, seen = await titles(finance, "finance")
    assert code in (200, 403) and seen == []
    assert await titles(marketer, "marketing", **{"X-Workspace": "marketing"}) == (200, ["Encore: Artwork"])
    assert await titles(await make_user(db_session, role="ae"), "ae") == (200, ["Encore: Artwork"])
