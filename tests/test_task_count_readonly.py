"""The globally polled task badge must not repair or write task assignments."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest


@pytest.mark.asyncio
async def test_task_count_only_reads_assigned_open_tasks():
    from app.api.v1.endpoints.tasks import get_task_count

    session = SimpleNamespace(
        execute=AsyncMock(return_value=Mock(scalar_one=Mock(return_value=7))),
        commit=AsyncMock(),
    )
    user = SimpleNamespace(id=uuid4(), is_admin=True)

    assert await get_task_count(session, user) == {"open": 7}
    session.execute.assert_awaited_once()
    session.commit.assert_not_awaited()


def _manual_mode(monkeypatch, repaired: int):
    from app.config import settings
    from app.services import tasks

    session = SimpleNamespace(commit=AsyncMock())

    class SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_args):
            return False

    repair = AsyncMock(return_value=repaired)
    monkeypatch.setattr(settings, "ENABLE_SYSTEM_TASKS", False)
    monkeypatch.setattr("app.database.task_session", lambda: SessionContext())
    monkeypatch.setattr(tasks, "backfill_open_task_assignments", repair)
    return session, repair


def test_scheduled_reconciliation_repairs_assignments_in_manual_mode(monkeypatch):
    """Task reads no longer sweep every open task, so in manual mode this job is
    the only workspace-wide assignment repair — it used to return "skipped"
    before ever reaching the repair."""
    from app.tasks.health import reconcile_recent_deal_tasks

    session, repair = _manual_mode(monkeypatch, repaired=3)

    assert reconcile_recent_deal_tasks.run() == {
        "status": "completed",
        "reason": "system_tasks_disabled",
        "deals_refreshed": 0,
        "assignments_repaired": 3,
    }
    repair.assert_awaited_once_with(session)
    session.commit.assert_awaited_once()


def test_manual_mode_with_nothing_to_repair_reports_a_noop(monkeypatch):
    from app.tasks.health import reconcile_recent_deal_tasks

    _manual_mode(monkeypatch, repaired=0)

    assert reconcile_recent_deal_tasks.run()["status"] == "noop"
