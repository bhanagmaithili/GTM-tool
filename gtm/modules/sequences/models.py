"""Sequences, their versions and steps, who's in one, and what happened at each step (migration 173)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class SequenceRecord(Base):
    __tablename__ = "sequences"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    # Nothing goes without a rep's click (spec section 21). Everything made from now on is.
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    # Sales or Partnerships (spec 46.4). A new row takes its writer's choice, else the workspace it's made in (gtm.platform.workspace).
    workspace: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    draft_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class VersionRecord(Base):
    __tablename__ = "sequence_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sequences.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)


class StepRecord(Base):
    __tablename__ = "sequence_steps"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sequences.id"))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sequence_versions.id", ondelete="CASCADE"))
    order: Mapped[int] = mapped_column("order", Integer, default=0)
    kind: Mapped[str] = mapped_column("type", String)
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    wait_amount: Mapped[int] = mapped_column(Integer, default=0)
    wait_unit: Mapped[str] = mapped_column(String(16), default="business_days")
    email_mode: Mapped[str | None] = mapped_column(String(16))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    thread_reply: Mapped[bool] = mapped_column(Boolean, default=True)
    ai_instructions: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    condition: Mapped[str | None] = mapped_column(String(32))
    variant_b: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    instantly_campaign_id: Mapped[str | None] = mapped_column(String)
    send_via: Mapped[str | None] = mapped_column(String)
    linkedin_category: Mapped[str | None] = mapped_column(String)
    ai_draft: Mapped[bool] = mapped_column(Boolean, default=False)
    goal: Mapped[str | None] = mapped_column(Text)


class EnrollmentRecord(Base):
    __tablename__ = "enrollments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id"))
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sequences.id"))
    # Sales or Partnerships (spec 46.4). A new row takes its writer's choice, else the workspace it's made in (gtm.platform.workspace).
    workspace: Mapped[str] = mapped_column(String(16))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sequence_versions.id", ondelete="SET NULL"))
    enrolled_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    sender_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    enrolled_at: Mapped[datetime] = mapped_column(DateTime)
    # A waiting enrollment doesn't start before this (a nurture coming back).
    start_after: Mapped[datetime | None] = mapped_column(DateTime)
    # Why it waits for start_after, set when it's made: "nurture" (a finished campaign the rep chose to bring back). None on older rows, which read as a plain start date.
    start_reason: Mapped[str | None] = mapped_column(String(16))
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String, default="active")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    paused_until: Mapped[datetime | None] = mapped_column(DateTime)
    pause_reason: Mapped[str | None] = mapped_column(Text)
    stop_reason: Mapped[str | None] = mapped_column(String(40))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime)
    gmail_thread_id: Mapped[str | None] = mapped_column(String(255))
    last_message_id: Mapped[str | None] = mapped_column(String(998))
    thread_subject: Mapped[str | None] = mapped_column(Text)
    group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Set when the person was started from an event's page (events/accounts_sequences.py). The foreign key to events (SET NULL) is in migration 561 only.
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    timezone: Mapped[str | None] = mapped_column(String(64))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime)
    reply_tone: Mapped[str | None] = mapped_column(String(16))
    # How the model read the reply (outreach/reply_tone.py): positive, negative or neutral. A rep's own reply_tone outranks it.
    reply_outcome: Mapped[str | None] = mapped_column(String(16))
    instantly_cleanup: Mapped[bool] = mapped_column(Boolean, default=False)
    # The enrollment they were moved here from (sequences.bulk): that one ended as taken out.
    moved_from_enrollment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("enrollments.id", ondelete="SET NULL"))


class RunRecord(Base):
    __tablename__ = "sequence_step_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("enrollments.id", ondelete="CASCADE"))
    step_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("sequence_steps.id", ondelete="SET NULL"))
    step_number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(20))
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    # A foreign key in the database (migration 173); tasks aren't mapped here.
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    variant: Mapped[str | None] = mapped_column(String(1))
    drafted_by_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    message_id: Mapped[str | None] = mapped_column(String(998))
    gmail_thread_id: Mapped[str | None] = mapped_column(String(255))
    sender_email: Mapped[str | None] = mapped_column(String(320))
    attention: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    outcome: Mapped[str | None] = mapped_column(String(40))
    bounced_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class SettingsRecord(Base):
    __tablename__ = "sequence_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class TemplateDraftRecord(Base):
    """A template the template writer was asked for from the step editor (Rakesh, 14 Nov 2026): the rep describes it, the writer answers, and
    Convert to template puts it into the step. It is not a step and not a draft to anyone: only the rep who asked sees it."""

    __tablename__ = "sequence_template_draft"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    # email, linkedin_connect or linkedin_message
    channel: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    in_thread: Mapped[bool] = mapped_column(Boolean, default=False)
    step_number: Mapped[int] = mapped_column(Integer, default=1)
    # writing, written, or failed (``note`` says why)
    status: Mapped[str] = mapped_column(String(10), default="writing")
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    asked_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
