"""Closing a task the deal cycle made for a commitment closes the commitment too, or it stays overdue on the deal."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.v1.endpoints import tasks as tasks_endpoint
from app.models.task import TaskUpdate


def _env(monkeypatch, **task):
    row = SimpleNamespace(
        id=uuid4(), task_type="system", source="outreach", enrollment_id=None, status="open", completed_at=datetime(2026, 11, 1),
        entity_type="deal", entity_id=uuid4(), updated_at=None, recurrence=None, **task,
    )
    monkeypatch.setattr(tasks_endpoint, "_can_manage_task", lambda *_: True)
    monkeypatch.setattr(tasks_endpoint, "_visible_entity_or_raise", AsyncMock())
    monkeypatch.setattr(tasks_endpoint, "_build_task_reads", AsyncMock(return_value=["read"]))
    session = SimpleNamespace(get=AsyncMock(return_value=row), execute=AsyncMock(), add=lambda _o: None, commit=AsyncMock(), refresh=AsyncMock())
    return row, session


@pytest.mark.parametrize(("status", "said"), [("completed", "done"), ("dismissed", "dropped"), ("open", "open")])
async def test_a_commitments_task_takes_the_commitment_with_it(monkeypatch, status, said):
    row, session = _env(monkeypatch, recommended_action="deal_commitment")
    await tasks_endpoint.update_task(row.id, TaskUpdate(status=status), session, SimpleNamespace(id=uuid4()))
    statement, values = session.execute.await_args.args
    assert "UPDATE deal_commitment" in str(statement) and values["status"] == said and values["task_id"] == row.id


async def test_any_other_task_leaves_commitments_alone(monkeypatch):
    row, session = _env(monkeypatch, recommended_action="follow_up_personally")
    await tasks_endpoint.update_task(row.id, TaskUpdate(status="completed"), session, SimpleNamespace(id=uuid4()))
    session.execute.assert_not_awaited()


async def test_changing_something_else_on_it_leaves_the_commitment_alone(monkeypatch):
    row, session = _env(monkeypatch, recommended_action="deal_commitment")
    await tasks_endpoint.update_task(row.id, TaskUpdate(title="Send the ROI by Friday"), session, SimpleNamespace(id=uuid4()))
    session.execute.assert_not_awaited()


async def test_a_task_on_an_agency_row_with_no_account_yet_can_be_closed():
    assert await tasks_endpoint._visible_entity_or_raise(SimpleNamespace(), SimpleNamespace(id=uuid4()), "sourcing_account", uuid4()) is None
