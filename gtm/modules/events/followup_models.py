"""Post-event: which reviewed sequence follows up each rating of lead (E49-2), and the scheduled post-event review with the decision kept on the event (E49-1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class EventFollowupSequenceRecord(Base):
    """For one event: the reviewed sequence that follows up each lead rating (hot, warm, cold). Starting it enrols the lead's person; every email still waits for a person in Review and send."""

    __tablename__ = "event_followup_sequences"
    __table_args__ = (UniqueConstraint("event_id", "workspace", "rating", name="uq_event_followup_rating"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    workspace: Mapped[str] = mapped_column(String(16), default="marketing", server_default="marketing")
    rating: Mapped[str] = mapped_column(String(8))
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sequences.id", ondelete="CASCADE"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    people_enrolled: Mapped[int] = mapped_column(default=0, server_default="0")
    people_left_out: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventPostReviewRecord(Base):
    """The post-event review of an event: scheduled when it is Done, asked of Studio five days later, read by the reviewers, and the decision (repeat, drop or change) saved here."""

    __tablename__ = "event_post_reviews"
    __table_args__ = (UniqueConstraint("event_id", "workspace", name="uq_event_post_review"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(12), default="scheduled", server_default="scheduled"
    )  # scheduled | asked | not_asked (the slot was off)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("studio_run_log.id", ondelete="SET NULL")
    )
    reviewers: Mapped[list] = mapped_column(JSONB, server_default="[]")  # user ids asked to read it (event settings)
    review: Mapped[dict] = mapped_column(
        JSONB, server_default="{}"
    )  # the agent's draft: summary, vs_goal, what_worked, what_didnt, recommendation, reasons, next_year_notes
    decision: Mapped[str | None] = mapped_column(String(8))  # repeat | drop | change
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
