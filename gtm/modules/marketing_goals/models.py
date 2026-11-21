"""mp_goal: one result goal (a motion, a category or one channel). mp_goal_target: its target history, append-only.

A goal's level and what it applies to, its metric and how it is measured never change after it is made (a different goal is a new record), so its history stays honest. Goals are archived, never deleted.
Output goals (pieces per period) are NOT here: they live on the channel (target_count, target_per and its setup).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, Text, event, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord  # noqa: F401  (the foreign keys below resolve through them)
from gtm.platform.db import Base


class GoalRecord(Base):
    __tablename__ = "mp_goal"
    __table_args__ = (
        CheckConstraint(
            "(level = 'motion' AND motion_id IS NOT NULL AND category IS NULL AND channel_id IS NULL) OR "
            "(level = 'category' AND category IS NOT NULL AND motion_id IS NULL AND channel_id IS NULL) OR "
            "(level = 'channel' AND channel_id IS NOT NULL AND motion_id IS NULL AND category IS NULL)",
            name="ck_mp_goal_level",
        ),
        Index("ix_mp_goal_channel", "channel_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    level: Mapped[str] = mapped_column(String(10))  # motion | category | channel
    motion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"))
    category: Mapped[str | None] = mapped_column(String(40))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mp_channel.id", ondelete="CASCADE"))
    metric: Mapped[str] = mapped_column(String(40))
    measured: Mapped[str] = mapped_column(String(10))  # week | month | quarter | date
    by_date: Mapped[date | None] = mapped_column(Date)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    red_below: Mapped[Decimal] = mapped_column(Numeric(5, 1), default=Decimal("50"), server_default="50")
    orange_below: Mapped[Decimal] = mapped_column(Numeric(5, 1), default=Decimal("75"), server_default="75")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GoalTargetRecord(Base):
    """Append-only: one row per target the goal has had, with the date it applies from. Never updated, never deleted."""

    __tablename__ = "mp_goal_target"
    __table_args__ = (Index("ix_mp_goal_target_goal", "goal_id", "effective_from"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    goal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_goal.id", ondelete="CASCADE"))
    target: Mapped[Decimal] = mapped_column(Numeric(16, 4))
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


@event.listens_for(GoalTargetRecord, "before_update")
@event.listens_for(GoalTargetRecord, "before_delete")
def _append_only(*_: object) -> None:
    raise RuntimeError("A goal's target history is append-only: change a target by adding a new one.")
