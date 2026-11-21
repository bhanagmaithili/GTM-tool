"""The plan's tables. Marketing only; every row is data an admin loads or edits, nothing here is seeded by a migration."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class MotionRecord(Base):
    __tablename__ = "mp_motion"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    letter: Mapped[str | None] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(120))
    purpose: Mapped[str | None] = mapped_column(Text)
    goal: Mapped[str | None] = mapped_column(Text)
    # People who lead it, a list of user ids (Be there has two); lead_note is free text for a role such as "Partnerships".
    lead_user_ids: Mapped[list[str]] = mapped_column(JSONB, server_default="[]", default=list)
    lead_note: Mapped[str | None] = mapped_column(String(200))
    verdict: Mapped[str | None] = mapped_column(String(20))
    verdict_reason: Mapped[str | None] = mapped_column(Text)
    verdict_set_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    verdict_set_at: Mapped[datetime | None] = mapped_column(DateTime)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The value of the Marketing task's program that files a task under this motion.
    program_value: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChannelRecord(Base):
    __tablename__ = "mp_channel"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), index=True)
    # Also the value of the Marketing task's channel that files a task under it.
    name: Mapped[str] = mapped_column(String(200))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    owner_note: Mapped[str | None] = mapped_column(String(200))
    rhythm: Mapped[str | None] = mapped_column(String(200))  # the old free-text note; the Target output below is the real setting
    target_count: Mapped[int | None] = mapped_column(Integer)  # Target output (X-9): N ...
    target_per: Mapped[str | None] = mapped_column(String(10))  # ... per week | fortnight | month, or 'once'
    works_in: Mapped[str | None] = mapped_column(String(30))
    approver_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approver_note: Mapped[str | None] = mapped_column(String(200))
    points_to_motion: Mapped[str | None] = mapped_column(String(40))  # a channel that only points at another motion (the Events channel on Be there reads the Events motion)
    owner_role: Mapped[str | None] = mapped_column(String(24))  # a role instead of a person (see roles.py); a chosen person wins
    approver_role: Mapped[str | None] = mapped_column(String(24))
    tool: Mapped[str | None] = mapped_column(String(200))
    measured_by: Mapped[str | None] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned")
    state_reason: Mapped[str | None] = mapped_column(String(300))
    result_so_far: Mapped[str | None] = mapped_column(Text)
    result_source: Mapped[str | None] = mapped_column(String(200))
    result_as_of: Mapped[datetime | None] = mapped_column(DateTime)
    linked_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    setup: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), default=dict)  # the setup page's sections (Phase 1, T1); {} = nothing set
    new_flow: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)  # the channel uses the new content flow (off until Rakesh signs the cutover)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    import_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TileRecord(Base):
    """One Results tile of a motion: its label, where its number comes from and the target. Configurable, never typed into the page."""

    __tablename__ = "mp_tile"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(200))
    source_kind: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")
    source_ref: Mapped[str | None] = mapped_column(String(200))
    target: Mapped[Decimal | None] = mapped_column(Numeric)
    context: Mapped[str | None] = mapped_column(String(200))
    window_days: Mapped[int | None] = mapped_column(Integer)
    value: Mapped[Decimal | None] = mapped_column(Numeric)
    value_source: Mapped[str | None] = mapped_column(String(200))
    value_as_of: Mapped[datetime | None] = mapped_column(DateTime)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class LogRecord(Base):
    """The Review log: what changed on a motion and why, by a person or by the System (a data load)."""

    __tablename__ = "mp_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))  # null = System
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)


class TrailRecord(Base):
    """Every create, edit, reassign, re-date, park, restart and delete on the plan: who, when, which field, old value, new value."""

    __tablename__ = "mp_trail"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), index=True)
    record_kind: Mapped[str] = mapped_column(String(20))  # motion, channel or item
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(20))  # create, edit, reassign, redate, park, restart, delete
    field: Mapped[str | None] = mapped_column(String(60))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)


class SourceRecord(Base):
    """A place leads come from, for one motion (CP1c): how it is captured and whether it reaches the CRM. ``attribution_key`` (field=value) maps leads to it so they can be counted."""

    __tablename__ = "mp_source"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(200))
    capture_method: Mapped[str | None] = mapped_column(Text)
    reaches_crm: Mapped[str] = mapped_column(String(8), default="no", server_default="no")
    attribution_key: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    import_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReportRecord(Base):
    """What one motion's report holds and who it is for (Ask 20). Nothing is sent from it: it is read on the page."""

    __tablename__ = "mp_report"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), unique=True)
    sections: Mapped[list] = mapped_column(JSONB, default=list)  # which parts it holds (vocabulary.REPORT_SECTIONS)
    recipients: Mapped[list] = mapped_column(JSONB, default=list)  # user ids it is for
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GuideRecord(Base):
    """One block of the How it feeds tab as an admin last edited it (Ask 24). A block with no row reads from the shipped default (guide.json)."""

    __tablename__ = "mp_guide"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    block: Mapped[str] = mapped_column(String(20), unique=True)
    rows: Mapped[list] = mapped_column(JSONB, default=list)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
