"""The never-log list (migration 168) and the read-only view of the mailboxes the legacy app syncs."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, column, func, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class NeverLogRecord(Base):
    __tablename__ = "email_never_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    value: Mapped[str] = mapped_column(String(320))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# Every column the mailbox views read, and deliberately not token_data (live OAuth tokens).
connections = table(
    "user_email_connections", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("email_address", String), column("signature", Text),
    column("last_sync_epoch", Integer), column("backfill_completed", Boolean), column("last_error", Text), column("is_active", Boolean),
    column("connected_at", DateTime), column("updated_at", DateTime),
)  # fmt: skip
