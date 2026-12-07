"""One person's current score (``lead_scores``, one row per inbound lead) and the history of how it changed (``lead_score_history``, append only: a timestamp and the reasons for every change)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class LeadScoreRecord(Base):
    __tablename__ = "lead_scores"

    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="CASCADE"), primary_key=True)
    profile: Mapped[int | None] = mapped_column(Integer)  # NULL = "Not enough data"
    activity: Mapped[int] = mapped_column(Integer, server_default="0")
    combined: Mapped[int | None] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(20))  # hot, ready_for_sdr, p1_nurture, p2_low_priority, disqualified: what the scores say
    reasons: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")  # {profile: [{label, points}], activity: [...], disqualified_for}
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    ready_at: Mapped[datetime | None] = mapped_column(DateTime)  # the first time the person was Ready for SDR or Hot: kept even if decay lowers the band later
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime)  # marketing pushed the person to Ready for SDR whatever the score; the score itself is not changed
    pushed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    push_reason: Mapped[str | None] = mapped_column(Text)


class LeadScoreHistoryRecord(Base):
    __tablename__ = "lead_score_history"
    __table_args__ = (Index("ix_lead_score_history_lead_at", "lead_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    profile: Mapped[int | None] = mapped_column(Integer)
    activity: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(20))
    why: Mapped[str] = mapped_column(Text)  # what changed, in words: "scored", "Pushed to sales: <reason>"
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
