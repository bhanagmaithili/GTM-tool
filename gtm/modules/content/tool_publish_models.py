"""Publish slots for tools other than the website (X-2): one switch per tool kind, and one row per piece that goes to a tool. Marketing only. No key is kept here: keys live in the tool connections."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.content.models import ContentPieceRecord  # noqa: F401  (the foreign key below resolves through it)
from gtm.modules.content_sequences.models import ContentSequenceRecord  # noqa: F401  (the newsletter's foreign key resolves through it)
from gtm.platform.db import Base


class PublishSlotRecord(Base):
    """One publish slot per tool kind. Seeded OFF; only an admin turns one on. `settings` holds what is not secret (a page id, a list id, the internal test addresses)."""

    __tablename__ = "content_publish_slots"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ToolPublishRecord(Base):
    """A piece on its way to a tool: ready (waiting for a person's click) or staged (a draft exists in the tool), then live. One row per piece."""

    __tablename__ = "content_tool_publishes"
    __table_args__ = (Index("ix_content_tool_publishes_state", "state", "checked_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    piece_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_pieces.id", ondelete="CASCADE"), unique=True)
    slot: Mapped[str] = mapped_column(String(48))
    state: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    key: Mapped[str | None] = mapped_column(String(64))  # this attempt's key: the tool is asked at most once per key
    external_id: Mapped[str | None] = mapped_column(String(200))  # the tool's own id (post, campaign, draft)
    url: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")  # what the tool told us that is worth showing (never a key)
    note: Mapped[str | None] = mapped_column(Text)  # plain words: why it failed, or what the check found
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    acted_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))  # who clicked Post
    acted_at: Mapped[datetime | None] = mapped_column(DateTime)
    live_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NewsletterRecord(Base):
    """What one newsletter (a content sequence of kind newsletter) delivers with: its own Brevo list and sender. Every column is optional: an empty one falls back to the Brevo slot's value. Name, rhythm, owner and approver stay on the sequence."""

    __tablename__ = "content_newsletters"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sequence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_sequences.id", ondelete="CASCADE"), unique=True)
    list_id: Mapped[int | None] = mapped_column()
    sender_name: Mapped[str | None] = mapped_column(String(200))
    sender_email: Mapped[str | None] = mapped_column(String(320))
    reply_to: Mapped[str | None] = mapped_column(String(320))
    test_addresses: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    reply_mailbox: Mapped[str | None] = mapped_column(String(320))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
