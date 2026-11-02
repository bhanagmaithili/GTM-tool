"""Refreshing a system task keeps its deadline instead of pushing it out
again, so it can actually go overdue."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.models.task import Task
from app.services import system_task_store


async def test_refresh_keeps_an_existing_system_task_deadline(monkeypatch):
    deadline = datetime(2026, 10, 1, 12, 0)
    existing = Task(id=uuid4(), entity_type="contact", entity_id=uuid4(), title="Old", task_type="system",
                    status="open", system_key="k", due_at=deadline)
    monkeypatch.setattr(system_task_store, "_resolve_task_assignee", AsyncMock(return_value=(None, None)))
    monkeypatch.setattr(system_task_store, "_find_open_system_task", AsyncMock(return_value=existing))
    session = SimpleNamespace(add=lambda _o: None, get=AsyncMock(return_value=None), scalar=AsyncMock(return_value=False))

    await system_task_store._upsert_system_task(
        session, entity_type="contact", entity_id=existing.entity_id, system_key="k", title="New",
        description="d", priority="medium", source="s", recommended_action=None,
    )
    assert existing.due_at == deadline and existing.title == "New"

    explicit = datetime(2026, 11, 1)
    await system_task_store._upsert_system_task(
        session, entity_type="contact", entity_id=existing.entity_id, system_key="k", title="New",
        description="d", priority="medium", source="s", recommended_action=None, due_at=explicit,
    )
    assert existing.due_at == explicit
