"""Marketing's analyst and press target list (fix-list #21, B21-1): who we pitch, at which outlet, where it stands. Marketing only. Nothing is sent from here."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class PressTargetRecord(Base):
    """One person at one outlet. The same name at the same outlet is one row (archived rows do not count); a row is archived, never deleted."""

    __tablename__ = "press_targets"
    __table_args__ = (
        Index("uq_press_targets_name_outlet", text("lower(name)"), text("lower(outlet)"), unique=True, postgresql_where=text("archived_at IS NULL")),
        Index("ix_press_targets_status", "status", "updated_at"),
        Index("ix_press_targets_owner", "owner_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))  # the person
    outlet: Mapped[str] = mapped_column(String(200))  # the firm or publication
    kind: Mapped[str] = mapped_column(String(16), server_default="other")  # analyst | journalist | podcast_host | other
    status: Mapped[str] = mapped_column(String(20), server_default="to_pitch")  # to_pitch | pitched | replied | briefing_booked | covered | not_now
    owner_id: Mapped[uuid.UUID | None] = _user()
    last_contact_on: Mapped[date | None] = mapped_column(Date)  # set by hand
    last_contact_set_by_id: Mapped[uuid.UUID | None] = _user()
    last_contact_set_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)
    content_piece_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("content_pieces.id", ondelete="SET NULL"))  # a piece of kind pitch; a read-only link
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_by_id: Mapped[uuid.UUID | None] = _user()
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PressTargetEventRecord(Base):
    """One line of a target's history: created, imported, changed (what, from, to), last contact set, archived or restored."""

    __tablename__ = "press_target_events"
    __table_args__ = (Index("ix_press_target_events_target", "target_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    target_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("press_targets.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PressMentionRecord(Base):
    """One analyst or press mention listed under a month's mentions entry (B21-3). The link to a target is optional and only ever set by a person, never by the match."""

    __tablename__ = "press_mentions"
    __table_args__ = (Index("uq_press_mentions_month_url", "month", text("lower(url)"), unique=True), Index("ix_press_mentions_target", "target_id"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    month: Mapped[date] = mapped_column(Date)  # the 1st of the month
    outlet: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2000))
    author: Mapped[str | None] = mapped_column(String(200))  # optional; narrows the suggested target to name + outlet
    target_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("press_targets.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
