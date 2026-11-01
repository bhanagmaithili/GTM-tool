"""The assignment repair moves the old auto-generated tasks with their record's owner, and leaves everyone else's alone."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.services import system_task_store as store


def _task(**over):
    return SimpleNamespace(**{"id": uuid4(), "task_type": "system", "source": "outreach", "status": "open", "entity_type": "contact", "entity_id": uuid4(), "assigned_to_id": None, "assigned_role": None, "created_by_id": None, "updated_at": None, **over})


def _session(tasks):
    result = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: tasks))
    return SimpleNamespace(execute=AsyncMock(return_value=result), add=lambda _row: None)


async def test_a_handed_over_follow_up_or_a_replys_decision_keeps_its_person(monkeypatch):
    resolve = AsyncMock(return_value=(None, None))
    monkeypatch.setattr(store, "_resolve_task_assignee", resolve)
    ae = uuid4()
    handed = _task(assigned_to_id=ae, recommended_action="follow_up_personally")
    reply = _task(assigned_to_id=ae, system_key="reply:1", recommended_action="pause_campaign")

    assert await store.backfill_open_task_assignments(_session([handed, reply])) == 0

    assert handed.assigned_to_id == ae and reply.assigned_to_id == ae
    resolve.assert_not_awaited()


async def test_an_ownerless_one_stays_ownerless_rather_than_picking_someone(monkeypatch):
    monkeypatch.setattr(store, "_resolve_task_assignee", AsyncMock(return_value=(uuid4(), "ae")))
    left = _task(recommended_action="follow_up_personally")

    assert await store.backfill_open_task_assignments(_session([left])) == 0

    assert left.assigned_to_id is None


async def test_an_old_auto_generated_task_still_follows_its_records_owner(monkeypatch):
    owner = uuid4()
    monkeypatch.setattr(store, "_resolve_task_assignee", AsyncMock(return_value=(owner, "ae")))
    old = _task(source="ai_emitter", assigned_to_id=uuid4())

    assert await store.backfill_open_task_assignments(_session([old])) == 1

    assert old.assigned_to_id == owner and old.assigned_role == "ae"


async def test_a_manual_task_with_nobody_goes_to_whoever_made_it(monkeypatch):
    monkeypatch.setattr(store, "_resolve_task_assignee", AsyncMock(return_value=(None, None)))
    maker = uuid4()
    manual = _task(task_type="manual", source="manual", created_by_id=maker)

    assert await store.backfill_open_task_assignments(_session([manual])) == 1

    assert manual.assigned_to_id == maker
