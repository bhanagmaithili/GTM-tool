"""Audits (CP1d): the list of audits, each run, and what runs found. Marketing only."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class AuditRecord(Base):
    __tablename__ = "mp_audit"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(60), unique=True)
    motion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mp_motion.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(12), default="studio", server_default="studio")  # studio, or crm_report (computed here)
    agent_id: Mapped[str | None] = mapped_column(String(64))
    mode: Mapped[str | None] = mapped_column(String(60))
    channel: Mapped[str | None] = mapped_column(String(200))  # the channel a finding is filed under when it names none
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")  # an admin can switch one audit off without touching the others
    slot: Mapped[str | None] = mapped_column(String(80))  # the name other parts of the CRM call it by, e.g. marketing.audit.site
    schedule: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual")  # manual, daily, weekly, monthly, before_event, before_publish
    schedule_day: Mapped[int | None] = mapped_column(Integer)  # weekly: 0 Monday .. 6 Sunday
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))  # who its findings go to first
    watch: Mapped[str | None] = mapped_column(Text)  # the community scout's watch list (one subreddit, forum, channel or keyword per line); empty for the others
    blocked_reason: Mapped[str | None] = mapped_column(String(200))  # why it cannot run at all (e.g. a report that needs a log that does not exist)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AuditRunRecord(Base):
    __tablename__ = "mp_audit_run"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)  # also the crm_run_id Studio answers with
    audit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_audit.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="running", server_default="running")  # running, succeeded, failed
    started_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    summary: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    found: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    new_found: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fixed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    output: Mapped[Any | None] = mapped_column(JSONB)


class FindingRecord(Base):
    __tablename__ = "mp_finding"
    __table_args__ = (UniqueConstraint("audit_id", "fingerprint"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_audit.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mp_audit_run.id", ondelete="SET NULL"))
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mp_audit_run.id", ondelete="SET NULL"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str | None] = mapped_column(Text)
    channel: Mapped[str | None] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(12), default="medium", server_default="medium")
    status: Mapped[str] = mapped_column(String(12), default="open", server_default="open")  # open, fixed, dismissed
    detail_hash: Mapped[str | None] = mapped_column(String(40))  # what the detail said when it was dismissed
    asset_ref: Mapped[str | None] = mapped_column(Text)  # the page url or asset id this finding is about (claims, website sanity): what blocks a staged piece
    screenshot_url: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict | None] = mapped_column(JSONB)  # what the audit said beyond the plain fields: {issue, excerpt, customer, approved_alternative} (claims audits)
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # fixed because a later run no longer found it: a person should look
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
