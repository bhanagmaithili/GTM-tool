"""Reading tasks must not sweep the whole workspace, and the Tasks page gets a
bounded slice of closed history with the paging reported in headers."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks, Response
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import tasks as tasks_endpoint
from app.config import settings


@pytest.fixture
def read_env(monkeypatch):
    backfill = AsyncMock()
    monkeypatch.setattr(tasks_endpoint, "backfill_open_task_assignments", backfill)
    monkeypatch.setattr(tasks_endpoint, "refresh_system_tasks_for_entity", AsyncMock())
    monkeypatch.setattr(tasks_endpoint, "_list_entity_tasks", AsyncMock(return_value=[]))
    monkeypatch.setattr(tasks_endpoint, "_build_task_reads", AsyncMock(return_value=[]))
    monkeypatch.setattr(tasks_endpoint, "_build_workspace_task_reads", AsyncMock(side_effect=lambda _s, tasks, _u: tasks))
    monkeypatch.setattr(tasks_endpoint, "_visible_task_entity_filter", AsyncMock(return_value=True))
    return backfill


@pytest.mark.parametrize("entity_type", ["contact", "company", "deal"])
@pytest.mark.parametrize("system_tasks", [False, True])
async def test_entity_task_list_only_repairs_that_entity(monkeypatch, read_env, entity_type, system_tasks):
    monkeypatch.setattr(settings, "ENABLE_SYSTEM_TASKS", system_tasks)
    entity_id = uuid4()
    deal = SimpleNamespace(ai_tasks_refreshed_at=None)
    monkeypatch.setattr(tasks_endpoint, "_visible_entity_or_raise", AsyncMock(return_value=deal))
    session = SimpleNamespace(commit=AsyncMock(), add=lambda _o: None)
    await tasks_endpoint.list_tasks(session, SimpleNamespace(id=uuid4()), Response(), BackgroundTasks(),
                                    entity_type=entity_type, entity_id=entity_id, include_closed=True,
                                    refresh_mode="auto")
    read_env.assert_awaited_once_with(session, entity_type=entity_type, entity_id=entity_id)


class _WorkspaceSession:
    def __init__(self, open_rows, closed_rows, closed_total):
        self.open_rows, self.closed_rows, self.closed_total = open_rows, closed_rows, closed_total
        self.statements = []
        self.commit = AsyncMock()

    async def execute(self, stmt):
        self.statements.append(stmt)
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        if sql.startswith("SELECT count(*)"):
            return SimpleNamespace(scalar_one=lambda: self.closed_total)
        rows = self.closed_rows if "tasks.status != " in sql else self.open_rows
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))


def _user():
    return SimpleNamespace(id=uuid4(), is_admin=False)


async def _workspace(session, **params):
    response = Response()
    defaults = dict(include_closed=False, task_type=None, entity_type=None, deal_id=None, scope="mine",
                    source=None, sequence_id=None, closed_limit=200, closed_offset=0)
    defaults.update(params)
    rows = await tasks_endpoint.list_workspace_tasks(session, _user(), response, **defaults)
    return rows, response


async def test_workspace_does_not_sweep_or_write(read_env):
    session = _WorkspaceSession(["open-1"], [], 0)
    rows, response = await _workspace(session)
    assert rows == ["open-1"]
    read_env.assert_not_awaited()
    session.commit.assert_not_awaited()
    assert "X-Beacon-Closed-Total" not in response.headers


async def test_workspace_pages_closed_history_and_reports_it(read_env):
    session = _WorkspaceSession(["open-1", "open-2"], ["done-1", "done-2"], 950)
    rows, response = await _workspace(session, include_closed=True, closed_limit=50, closed_offset=100)
    assert rows == ["open-1", "open-2", "done-1", "done-2"]  # open queue first, never capped
    assert response.headers["X-Beacon-Closed-Total"] == "950"
    assert response.headers["X-Beacon-Closed-Limit"] == "50"
    assert response.headers["X-Beacon-Closed-Offset"] == "100"
    closed_sql = str(session.statements[-1].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "LIMIT 50 OFFSET 100" in closed_sql
    open_sql = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "LIMIT" not in open_sql


def test_closed_history_has_a_bounded_default():
    import inspect

    params = inspect.signature(tasks_endpoint.list_workspace_tasks).parameters
    assert params["closed_limit"].default.default == tasks_endpoint.WORKSPACE_CLOSED_TASKS_DEFAULT_LIMIT == 200
    assert params["closed_offset"].default.default == 0
