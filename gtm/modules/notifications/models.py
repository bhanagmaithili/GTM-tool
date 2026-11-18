"""Notifications' tables: the spaces, the rules, the settings around them, and every send."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class NotificationSettingsRecord(Base):
    """One row: the global pause, who stands in when nobody owns something, and which mailbox email goes from."""

    __tablename__ = "notification_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    # Intent results are kept and shown, and nobody's told (spec 31.3). On until someone turns it off.
    intent_silent_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    fallback_emails: Mapped[list[str]] = mapped_column(JSONB, default=list)
    sales_reviewers: Mapped[list[str]] = mapped_column(JSONB, default=list)
    partner_reviewers: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # None sends from the Report Sender.
    sender_mailbox: Mapped[str | None] = mapped_column(String)
    # Google Chat IDs by email, where the email alone doesn't mention them.
    chat_user_ids: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    # Where the scheduled checks have got to.
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChatSpaceRecord(Base):
    __tablename__ = "notification_chat_spaces"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Spaces the CRM relies on by name.
    key: Mapped[str | None] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    webhook_sealed: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Emails the Partnership leads 24-hour alert tags (migration 533); empty = the partner SDR and the partner reviewers.
    late_alert_emails: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NotificationRuleRecord(Base):
    __tablename__ = "notification_rules"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    key: Mapped[str | None] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    event: Mapped[str] = mapped_column(String)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=100)
    # Of an event's exclusive rules, only the first that matches fires, so one alert isn't told three ways.
    exclusive: Mapped[bool] = mapped_column(Boolean, default=False)
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    chat_space_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("notification_chat_spaces.id", ondelete="SET NULL"))
    # Where the Partnerships and Marketing sides post, by workspace ({"partner": space id}); Sales uses chat_space_id. A side with no entry, or whose space is missing, off or without a webhook, posts where it always has.
    chat_space_by_workspace: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    send_email: Mapped[bool] = mapped_column(Boolean, default=False)
    recipients: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    tags: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # instant, or digest to hold them for a daily send. Scheduled events run on schedule either way.
    timing: Mapped[str] = mapped_column(String(8), default="instant")
    schedule: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    dedupe_hours: Mapped[int] = mapped_column(Integer, default=0)
    followup_hours: Mapped[int | None] = mapped_column(Integer)
    chat_template: Mapped[str] = mapped_column(Text, default="")
    email_subject: Mapped[str] = mapped_column(Text, default="")
    email_template: Mapped[str] = mapped_column(Text, default="")
    last_run_on: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class NotificationSendRecord(Base):
    """Every send, as it went or why it didn't. Rows start pending, and the tick delivers them."""

    __tablename__ = "notification_sends"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("notification_rules.id", ondelete="SET NULL"))
    rule_name: Mapped[str] = mapped_column(String, default="")
    event: Mapped[str] = mapped_column(String)
    channel: Mapped[str] = mapped_column(String(8))
    chat_space_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("notification_chat_spaces.id", ondelete="SET NULL"))
    recipients: Mapped[list[str]] = mapped_column(JSONB, default=list)
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    html: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    followup_due_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
