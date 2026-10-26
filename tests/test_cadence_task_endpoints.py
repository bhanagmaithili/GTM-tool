"""Closing a sequence step through the generic Tasks endpoints moves its
enrollment; editing a sequence never strands an open step; a used sequence
can't be deleted out from under its history."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.api.v1.endpoints import sequences as seq_endpoint
from app.api.v1.endpoints import tasks as tasks_endpoint
from app.core.exceptions import ConflictError
from app.models.sequence import Sequence, SequenceStep
from app.models.task import Task, TaskUpdate


def _cadence_task(**fields) -> Task:
    owner = uuid4()
    values = dict(id=uuid4(), entity_type="contact", entity_id=uuid4(), title="Enterprise — Step 1/3: Call",
                  task_type="manual", status="open", source="cadence", enrollment_id=uuid4(),
                  step_id=uuid4(), created_by_id=owner, assigned_to_id=owner)
    values.update(fields)
    return Task(**values)


@pytest.fixture
def task_env(monkeypatch):
    complete = AsyncMock()
    remove = AsyncMock()
    monkeypatch.setattr(tasks_endpoint, "complete_cadence_step", complete)
    monkeypatch.setattr(tasks_endpoint, "remove_enrollment", remove)
    monkeypatch.setattr(tasks_endpoint, "_visible_entity_or_raise", AsyncMock())
    monkeypatch.setattr(tasks_endpoint, "_build_task_reads", AsyncMock(side_effect=lambda _s, tasks: tasks))
    return SimpleNamespace(complete=complete, remove=remove)


def _session(task):
    return SimpleNamespace(get=AsyncMock(return_value=task), add=Mock(), flush=AsyncMock(),
                           commit=AsyncMock(), refresh=AsyncMock(), execute=AsyncMock(), delete=AsyncMock())


async def test_completing_a_step_task_advances_its_enrollment(task_env):
    task = _cadence_task()
    session = _session(task)
    user = SimpleNamespace(id=task.assigned_to_id, is_admin=False)
    await tasks_endpoint.update_task(task.id, TaskUpdate(status="completed", description="called"), session, user)
    task_env.complete.assert_awaited_once_with(session, task_id=task.id)
    task_env.remove.assert_not_awaited()
    # The engine claims the task itself; the generic path must not pre-close it.
    assert task.status == "open"
    assert task.description == "called"


async def test_dismissing_a_step_task_ends_its_enrollment(task_env):
    task = _cadence_task()
    session = _session(task)
    await tasks_endpoint.update_task(task.id, TaskUpdate(status="dismissed"), session,
                                     SimpleNamespace(id=uuid4(), is_admin=True))
    task_env.remove.assert_awaited_once_with(session, enrollment_id=task.enrollment_id)
    task_env.complete.assert_not_awaited()


async def test_manual_task_completion_is_unchanged(task_env):
    task = _cadence_task(source="manual", enrollment_id=None, step_id=None)
    session = _session(task)
    await tasks_endpoint.update_task(task.id, TaskUpdate(status="completed"), session,
                                     SimpleNamespace(id=task.assigned_to_id, is_admin=False))
    assert task.status == "completed" and task.completed_at is not None
    session.commit.assert_awaited_once()
    task_env.complete.assert_not_awaited()


async def test_deleting_an_open_step_task_ends_its_enrollment(task_env):
    task = _cadence_task()
    session = _session(task)
    await tasks_endpoint.delete_task(task.id, session, SimpleNamespace(id=task.created_by_id, is_admin=False))
    task_env.remove.assert_awaited_once_with(session, enrollment_id=task.enrollment_id)
    session.delete.assert_awaited_once_with(task)


async def test_deleting_a_finished_step_task_leaves_the_enrollment(task_env):
    task = _cadence_task(status="completed")
    session = _session(task)
    await tasks_endpoint.delete_task(task.id, session, SimpleNamespace(id=uuid4(), is_admin=True))
    task_env.remove.assert_not_awaited()


# ── sequence edits and deletes ───────────────────────────────────────────────

def _steps(sequence_id, count):
    return [SequenceStep(id=uuid4(), sequence_id=sequence_id, order=i, type="call", delay_minutes=0)
            for i in range(count)]


async def test_shrinking_a_sequence_closes_tasks_on_removed_steps(monkeypatch):
    owner = SimpleNamespace(id=uuid4(), is_admin=False, name="Owner")
    sequence = Sequence(id=uuid4(), name="Enterprise", owner_id=owner.id)
    existing = _steps(sequence.id, 3)
    close = AsyncMock(return_value=1)
    retitle = AsyncMock()
    monkeypatch.setattr(seq_endpoint, "close_tasks_for_removed_steps", close)
    monkeypatch.setattr(seq_endpoint, "retitle_open_step_tasks", retitle)
    results = iter([existing, existing[:2]])
    session = SimpleNamespace(
        get=AsyncMock(return_value=sequence), add=Mock(), delete=AsyncMock(), flush=AsyncMock(),
        commit=AsyncMock(), refresh=AsyncMock(),
        execute=AsyncMock(side_effect=lambda _s: SimpleNamespace(
            scalars=lambda rows=next(results, None): SimpleNamespace(all=lambda: rows),
            scalar_one=lambda: 0,
        )),
    )
    payload = seq_endpoint.SequenceCreatePayload(name="Enterprise v2", shared=False,
                                                 steps=[{"type": "call"}, {"type": "email"}])
    await seq_endpoint.update_sequence(sequence.id, payload, session, owner)

    close.assert_awaited_once_with(session, step_ids=[existing[2].id])
    session.delete.assert_awaited_once_with(existing[2])
    retitle.assert_awaited_once()
    assert retitle.call_args.kwargs["sequence_name"] == "Enterprise v2"


async def test_used_sequence_cannot_be_deleted(monkeypatch):
    owner = SimpleNamespace(id=uuid4(), is_admin=False)
    sequence = Sequence(id=uuid4(), name="Enterprise", owner_id=owner.id)
    session = SimpleNamespace(get=AsyncMock(return_value=sequence), delete=AsyncMock(), commit=AsyncMock(),
                              execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [("active", 2), ("completed", 5)])))
    with pytest.raises(ConflictError, match=r"7 enrollment\(s\) \(2 active\)"):
        await seq_endpoint.delete_sequence(sequence.id, session, owner)
    session.delete.assert_not_awaited()
    session.commit.assert_not_awaited()


async def test_unused_sequence_still_deletes():
    owner = SimpleNamespace(id=uuid4(), is_admin=False)
    sequence = Sequence(id=uuid4(), name="Enterprise", owner_id=owner.id)
    steps = _steps(sequence.id, 2)
    results = iter([SimpleNamespace(all=lambda: []), SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: steps))])
    session = SimpleNamespace(get=AsyncMock(return_value=sequence), delete=AsyncMock(), commit=AsyncMock(),
                              execute=AsyncMock(side_effect=lambda _s: next(results)))
    await seq_endpoint.delete_sequence(sequence.id, session, owner)
    assert session.delete.await_count == 3
    session.commit.assert_awaited_once()
