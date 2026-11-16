"""Event deliverables T2: an event is a task subject. Created in the classic dialog, in the assignee's workspace, shown with the event's name. Sends nothing."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.api.v1.endpoints.tasks import create_task
from app.core.exceptions import ValidationError
from app.models.task import TaskCreate
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_foundation import new_event


async def _marketer(session):
    user = await make_user(session, role="marketing")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user


def _by(user):
    return SimpleNamespace(id=user)


async def _make(session, event_id, by, **fields):
    return await create_task(TaskCreate(entity_type="event", entity_id=event_id, title="Send the artwork", **fields), session, _by(by))


async def test_a_task_about_an_event_is_made_and_takes_the_assignees_workspace(db_session):
    admin, marketer, rep = await make_user(db_session, role="admin"), await _marketer(db_session), await make_user(db_session, role="ae")
    event = await new_event(db_session, admin)
    for_marketer = await _make(db_session, event.id, rep, assigned_to_id=marketer)
    for_rep = await _make(db_session, event.id, rep)  # nobody named: it is the maker's own
    found = {r.id: r.workspace for r in (await db_session.execute(text("SELECT id, workspace FROM tasks WHERE entity_type = 'event'"))).all()}
    assert found[for_marketer.id] == "marketing"  # a Marketing person's task is in Marketing, whoever made it
    assert found[for_rep.id] == event.workspace == "sales"
    assert for_marketer.entity_type == "event" and for_marketer.entity_id == event.id and for_marketer.assigned_to_id == marketer


async def test_a_task_about_an_event_that_does_not_exist_is_refused_clearly(db_session):
    rep = await make_user(db_session, role="ae")
    with pytest.raises(ValidationError, match="That event doesn't exist"):
        await _make(db_session, uuid.uuid4(), rep)
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE entity_type = 'event'"))).scalar() == 0


async def test_an_event_task_names_the_event_and_its_first_day_and_the_event_page_lists_it(api, db_session):
    rep = await make_user(db_session, role="ae")
    event = await new_event(db_session, await make_user(db_session, role="admin"))
    await _make(db_session, event.id, rep, due_at=None)
    headers = bearer(token_for(rep, "ae"))
    listed = (await api.get(f"/api/v2/tasks?entity_type=event&entity_id={event.id}", headers=headers)).json()
    assert [t["title"] for t in listed] == ["Send the artwork"]
    record = listed[0]["record"]
    assert record["type"] == "event" and record["id"] == str(event.id) and record["name"] == event.name
    assert record["subtitle"] == f"{event.date_start:%b} {event.date_start.day}, {event.date_start.year}"
    queue = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=headers)).json()["items"]
    assert [t["record"]["name"] for t in queue] == [event.name]


async def test_a_task_whose_event_was_removed_still_lists_with_no_record(api, db_session):
    rep = await make_user(db_session, role="ae")
    event = await new_event(db_session, await make_user(db_session, role="admin"))
    made = await _make(db_session, event.id, rep)
    await db_session.execute(text("UPDATE tasks SET entity_id = :gone WHERE id = :id"), {"gone": uuid.uuid4(), "id": made.id})
    queue = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=bearer(token_for(rep, "ae")))).json()["items"]
    assert [t["record"] for t in queue] == [None]
