"""The access log: who viewed as whom, changed a permission or a teammate, exported, deleted in bulk or wiped.

Append-only (a database trigger refuses updates and deletes). Both apps write to it; only holders of
"Read the audit log" read it. Row-level history of records is ``gtm.platform.audit``; this is about access.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

ACTIONS = {
    "view_as": "Viewed as someone",
    "view_as_write": "Made a change while viewing as someone",
    "role_permissions": "Changed a role's permissions",
    "personal_permission": "Changed someone's permissions",
    "user_created": "Added a teammate",
    "user_updated": "Changed a teammate",
    "user_deleted": "Removed a teammate",
    "export": "Exported data",
    "bulk_delete": "Deleted in bulk",
    "wipe": "Wiped workspace data",
    "integration_key": "Changed an integration key",
    "domain_link": "Linked a sign-in domain",
    "extension_connected": "Connected the Chrome extension",
    "intent_silent_mode": "Changed intent silent mode",
    "feedback_access": "Changed who can use the Feedback board",
    "sequence_override": "Overrode a sequence blocker",
    "feedback_ai_read": "Turned the AI read of feedback on or off",
    "feedback_key": "Changed a Feedback board key",
    "salesnav_saves_no_calibration": "Turned on lead saving with no calibration",
}


class AccessEventRecord(Base):
    __tablename__ = "access_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Plain ids, not foreign keys: an entry outlives the teammate it names.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    impersonated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(40))
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(80))
    summary: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


async def record(
    session: AsyncSession,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    summary: str,
    target_type: str | None = None,
    target_id: object | None = None,
    detail: dict[str, Any] | None = None,
    impersonated_by: uuid.UUID | None = None,
) -> None:
    """Add an entry to the caller's transaction; it commits (or rolls back) with the change it describes."""
    session.add(AccessEventRecord(
        id=uuid.uuid4(), occurred_at=datetime.now(UTC), actor_id=actor_id, impersonated_by=impersonated_by, action=action, summary=summary[:2000],
        target_type=target_type, target_id=str(target_id) if target_id is not None else None, detail=detail or {},
    ))  # fmt: skip
