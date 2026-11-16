"""Marketing's backlog (X-8): candidate items per channel (a content topic, an ad angle, an event, an outreach play) that a channel owner accepts, edits or rejects.

Marketing only. An item comes from a Studio suggestion (source 'agent', always created as Suggested) or from a person (source 'person', created as Accepted). Nothing here sends or posts.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)

OPEN = ("suggested", "accepted", "scheduled")  # an item in one of these is "in the backlog": a second one with the same title key is refused


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class BacklogItemRecord(Base):
    __tablename__ = "marketing_backlog_items"
    __table_args__ = (
        Index("ix_marketing_backlog_channel_status", "channel_id", "status"),
        Index("uq_marketing_backlog_fingerprint", "channel_id", "fingerprint", unique=True, postgresql_where=text("fingerprint IS NOT NULL")),
        Index("uq_marketing_backlog_open_title", "channel_id", "dedupe_key", unique=True, postgresql_where=text("status IN ('suggested','accepted','scheduled')")),
        Index("uq_marketing_backlog_idempotency", "channel_id", "idempotency_key", unique=True, postgresql_where=text("idempotency_key IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_channel.id", ondelete="CASCADE"))  # the Marketing plan's channel row (its owner decides)
    kind: Mapped[str] = mapped_column(String(20), server_default="content_topic")  # content_topic | ad_angle | event | outreach_play (content first; the others share the table)
    title: Mapped[str] = mapped_column(String(300))
    why_now: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSONB, server_default="[]")  # [{source, ref, excerpt}]: where the idea came from
    target_phrase: Mapped[str | None] = mapped_column(String(300))
    audience: Mapped[str | None] = mapped_column(String(300))
    angle: Mapped[str | None] = mapped_column(String(300))
    suggested_format: Mapped[str | None] = mapped_column(String(60))
    priority: Mapped[int | None] = mapped_column(Integer)  # 1 (highest) to 5, from the agent; the owner's own order is accepted_at
    fact_ids: Mapped[list] = mapped_column(JSONB, server_default="[]")  # approved facts (client_facts ids) the item may use
    source: Mapped[str] = mapped_column(String(10), server_default="person")  # agent | person
    added_by_id: Mapped[uuid.UUID | None] = _user()  # empty for an agent suggestion
    status: Mapped[str] = mapped_column(String(12), server_default="suggested")  # suggested | accepted | scheduled | done | rejected
    reject_reason: Mapped[str | None] = mapped_column(Text)
    accepted_by_id: Mapped[uuid.UUID | None] = _user()
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    sequence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # set when a content sequence run takes it as its theme (Scheduled)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    piece_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    fingerprint: Mapped[str | None] = mapped_column(String(120))  # the agent's own key for the idea: never suggested twice for a channel
    dedupe_key: Mapped[str] = mapped_column(String(300))  # the normalised title: the second guard
    idempotency_key: Mapped[str | None] = mapped_column(String(120))  # the Studio callback that created it
    studio_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    awaiting_approval: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)  # P5: an agent suggestion the owner accepted, waiting for the approval step
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BacklogEventRecord(Base):
    """One line of an item's trail: created, edited (what changed), accepted, rejected (with the reason), reopened, scheduled, done."""

    __tablename__ = "marketing_backlog_events"
    __table_args__ = (Index("ix_marketing_backlog_events_item", "item_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("marketing_backlog_items.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
