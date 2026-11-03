"""The system tasks campaigns raise (spec 21.4 and 21.8). A person decides each one on Review & send."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text, column, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.platform import workspace

tasks = table(
    "tasks", column("id", UUID(as_uuid=True)), column("entity_type", String), column("entity_id", UUID(as_uuid=True)), column("task_type", String), column("title", Text), column("description", Text), column("status", String),
    column("priority", String), column("source", String), column("recommended_action", String), column("action_payload", JSONB), column("system_key", String), column("due_at"), column("enrollment_id", UUID(as_uuid=True)),
    column("created_by_id", UUID(as_uuid=True)), column("assigned_to_id", UUID(as_uuid=True)), column("accepted_at"), column("completed_at"), column("created_at"), column("updated_at"), column("workspace", String),
)  # fmt: skip
_enrollments = table("enrollments", column("id", UUID(as_uuid=True)), column("workspace", String))


async def add(
    session: AsyncSession, *, action: str, title: str, description: str | None, entity_type: str, entity_id: uuid.UUID, assigned_to: uuid.UUID | None, payload: dict[str, Any], system_key: str, now: datetime, enrollment_id: uuid.UUID | None = None, due_at: datetime | None = None,
    of: str | None = None,
) -> uuid.UUID | None:  # fmt: skip
    """One open task per key, however many times this is asked for. It belongs to its campaign's workspace, else to ``of``,
    else to the one it's raised in (46.4)."""
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == system_key, tasks.c.status == "open").limit(1)):
        return None
    if of is None and enrollment_id is not None:
        of = await session.scalar(select(_enrollments.c.workspace).where(_enrollments.c.id == enrollment_id))
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type=entity_type, entity_id=entity_id, task_type="system", title=title[:500], description=description, status="open", priority="medium", source=TASK_SOURCE, recommended_action=action, action_payload=payload,
        system_key=system_key, due_at=due_at or now, enrollment_id=enrollment_id, assigned_to_id=assigned_to, created_at=now, updated_at=now, workspace=of or workspace.current(session),
    ))  # fmt: skip
    return task_id


async def close(session: AsyncSession, *, now: datetime, status: str, task_id: uuid.UUID | None = None, system_key: str | None = None) -> None:
    """Completed or dismissed, once."""
    conditions = [tasks.c.status == "open", tasks.c.source == TASK_SOURCE]
    conditions.append(tasks.c.id == task_id if task_id else tasks.c.system_key == system_key)
    await session.execute(update(tasks).where(*conditions).values(status=status, completed_at=now, updated_at=now, **({"accepted_at": now} if status == "completed" else {})))
