"""What Watchtower sends from a rep's LinkedIn (spec 36.6). The foreign keys are in the database (migration 215), and left out here so this model needs nothing else loaded."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class LinkedInSendItemRecord(Base):
    """One approved connection request or message. The text is frozen at approval: changing it means approving it again. No draft means a rep typed it and pressed Send."""

    __tablename__ = "linkedin_send_queue"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    draft_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    campaign_step_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="approved")
    approved_at: Mapped[datetime] = mapped_column(DateTime)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    picked_at: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    detail: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # A failed send waits for the next working day.
    not_before: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_profile_url: Mapped[str | None] = mapped_column(Text)
    # A rep pressed Send now: it goes first, and even outside their working hours (spec 43.2).
    send_now: Mapped[bool] = mapped_column(Boolean, default=False)
    # The rep said they'd already sent this connection request (interim Mark sent): what Watchtower finds decides the step.
    marked_by_rep: Mapped[bool] = mapped_column(Boolean, default=False)
    send_now_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LinkedInSendRepRecord(Base):
    """One rep's switch and mode. paused_until and pause_reason are ignored leftovers, dropped in a later migration. A rep stays off until someone turns them on, so nobody without the extension has a step waiting on it."""

    __tablename__ = "linkedin_send_rep"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(10), default="auto")
    # From their browser, so the working hours are theirs.
    timezone: Mapped[str | None] = mapped_column(String(64))
    # An admin's fix for someone whose computer isn't on the hours they work. It wins over their browser's.
    timezone_set: Mapped[str | None] = mapped_column(String(64))
    # They chose "Any time the Watchtower tab is open" in Watchtower.
    any_hours: Mapped[bool] = mapped_column(Boolean, default=False)
    paused_until: Mapped[datetime | None] = mapped_column(DateTime)
    pause_reason: Mapped[str | None] = mapped_column(Text)
    failures_in_row: Mapped[int] = mapped_column(Integer, default=0)
    last_poll_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_client: Mapped[str | None] = mapped_column(String(100))
    # What its /health and /diag said it is, as a bare number (0.3.8).
    watchtower_version: Mapped[str | None] = mapped_column(String(16))
    # Any call from its Watchtower (0.3.9 no longer polls the send queue, so last_poll_at goes stale), and its monitor and sent-invitations reads.
    watchtower_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    monitor_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    sweep_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    sweep_total: Mapped[int | None] = mapped_column(Integer)
    sweep_read_count: Mapped[int | None] = mapped_column(Integer)
    # The catch-up status: what its reads brought in.
    sweep_received: Mapped[int | None] = mapped_column(Integer)
    monitor_conversations: Mapped[int] = mapped_column(Integer, default=0)
    monitor_dropped: Mapped[int] = mapped_column(Integer, default=0)
    sweep_matched: Mapped[int | None] = mapped_column(Integer)
    sweep_dropped: Mapped[int | None] = mapped_column(Integer)
    connections_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    connections_received: Mapped[int | None] = mapped_column(Integer)
    connections_matched: Mapped[int | None] = mapped_column(Integer)
    connections_dropped: Mapped[int | None] = mapped_column(Integer)
    monitor_matched: Mapped[int] = mapped_column(Integer, default=0)
    backfilled: Mapped[int] = mapped_column(Integer, default=0)
    # Its own last-24-hour numbers, from the X-Beacon-Stats header (0.4.8 and later): see stats24.py.
    stats24: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    stats24_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LinkedInSendSettingsRecord(Base):
    __tablename__ = "linkedin_send_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LinkedInSendEventRecord(Base):
    """An acceptance, reply or withdrawal Watchtower read, kept so the same one is never handled twice."""

    __tablename__ = "linkedin_send_event"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    external_id: Mapped[str] = mapped_column(String(255))
    type: Mapped[str] = mapped_column(String(12))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LinkedInSendHealthRecord(Base):
    """A warning LinkedIn showed a rep, and what stopped their sending."""

    __tablename__ = "linkedin_send_health"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    type: Mapped[str] = mapped_column(String(12))
    detail: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime)


class LinkedInWatchtowerDiagRecord(Base):
    """One thing a rep's Watchtower reported about itself: the page type it was on and a result word, never message or post content. Kept 30 days."""

    __tablename__ = "linkedin_watchtower_diag"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    at: Mapped[datetime] = mapped_column(DateTime)
    kind: Mapped[str] = mapped_column(String(40))
    page: Mapped[str | None] = mapped_column(String(40))
    result: Mapped[str | None] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(String(120))
    v: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LinkedInConfirmationRecord(Base):
    """Watchtower's reading confirmed a connect or message step for a rep. No text: only who, which kind, how it was seen and when."""

    __tablename__ = "linkedin_confirmation"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(12))
    at: Mapped[datetime] = mapped_column(DateTime)


class LinkedInObservedKeyRecord(Base):
    """A hash of one thing a rep's Watchtower reported (rep, person, direction, label, text), so reading it again adds nothing. Never the text."""

    __tablename__ = "linkedin_observed_key"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LinkedInSeenRecord(Base):
    """What a rep's Watchtower reads showed about one matched prospect, kept so a step made or approved later can still be matched (Rakesh, 12 Nov 2026).

    A pending invitation (with the day it was sent) or a connection (with the day it was made), for the rep and a prospect in the CRM only: nobody else's connections are kept.
    Never any text."""

    __tablename__ = "linkedin_seen"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10))  # invite (pending) or connected
    event_on: Mapped[date | None] = mapped_column(Date)  # the day it was sent or made, as far as LinkedIn's label says
    source: Mapped[str] = mapped_column(String(12))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)


from gtm.modules.linkedin_send.models_match import LinkedInLearnedAddressRecord, LinkedInSuggestionRecord  # noqa: E402,F401  (registered with the rest)
from gtm.modules.linkedin_send.models_log import LinkedInIntakeArchiveRecord, LinkedInIntakeLogRecord  # noqa: E402,F401  (registered with the rest)
from gtm.modules.linkedin_send.models_loop import LinkedInExpectationRecord  # noqa: E402,F401  (registered with the rest)
