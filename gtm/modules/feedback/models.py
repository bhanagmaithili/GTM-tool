"""One piece of feedback as a task on the board, what's happened to it, and who can use the board."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.sourcing.models import CommentAudioRecord  # noqa: F401  (the table audio_id points at)
from gtm.platform.db import Base
from gtm.modules.feedback.vocabulary import REVIEW


class FeedbackRecord(Base):
    __tablename__ = "feedback"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Who said it, always the real person. Someone viewing as a rep is sender, and the rep is viewing_as.
    sender_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    viewing_as_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    page: Mapped[str] = mapped_column(String(500))
    text: Mapped[str | None] = mapped_column(Text)
    audio_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_comment_audio.id", ondelete="SET NULL"))
    transcript: Mapped[str | None] = mapped_column(Text)
    transcript_status: Mapped[str | None] = mapped_column(String(8))
    transcript_error: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(String(20), default=REVIEW)
    # How it reached approval: Fix on priority, or from the roadmap.
    track: Mapped[str | None] = mapped_column(String(12))
    category: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(String(200))
    proposed_solution: Mapped[str | None] = mapped_column(Text)
    # What the approver approved, kept as it was, so the build follows that and not a later edit.
    approved_solution: Mapped[str | None] = mapped_column(Text)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    suggested_duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("feedback.id", ondelete="SET NULL"))
    suggested_duplicate_reason: Mapped[str | None] = mapped_column(Text)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("feedback.id", ondelete="SET NULL"))
    branch: Mapped[str | None] = mapped_column(String(200))
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    what_changed: Mapped[str | None] = mapped_column(Text)
    where_to_check: Mapped[str | None] = mapped_column(Text)
    blocked_question: Mapped[str | None] = mapped_column(Text)
    built_at: Mapped[datetime | None] = mapped_column(DateTime)
    live_at: Mapped[datetime | None] = mapped_column(DateTime)
    live_sha: Mapped[str | None] = mapped_column(String(64))
    ai_read_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class FeedbackActivityRecord(Base):
    """A comment, a stage change or an edit: who, when and what. Nothing here is changed afterwards."""

    __tablename__ = "feedback_activity"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    feedback_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feedback.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(12))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    # A machine's name, where nobody signed in did it.
    actor_label: Mapped[str | None] = mapped_column(String(40))
    from_stage: Mapped[str | None] = mapped_column(String(20))
    to_stage: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str | None] = mapped_column(Text)
    # Whether the build follows this comment: a reviewer's before approval, an approver's at any time.
    steers: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class FeedbackAttachmentRecord(Base):
    """A screenshot or a screen recording on a piece of feedback. The bytes go 90 days after the task is live or closed; the row stays."""

    __tablename__ = "feedback_attachments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    feedback_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feedback.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(5))  # image or video
    content_type: Mapped[str] = mapped_column(String(30))  # from the file's first bytes, never from what the browser said
    filename: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    thumbnail: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)  # an image's small preview, made in the browser
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)


class FeedbackSettingsRecord(Base):
    __tablename__ = "feedback_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    viewers: Mapped[list[Any]] = mapped_column(JSON)
    reviewers: Mapped[list[Any]] = mapped_column(JSON)
    approvers: Mapped[list[Any]] = mapped_column(JSON)
    ai_read_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class FeedbackKeyRecord(Base):
    """A key for a machine. "build" reads approved work and reports progress, and "live" marks what a checked deploy carried, so whoever builds can't say it's live. Only the hash is kept."""

    __tablename__ = "feedback_keys"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    scope: Mapped[str] = mapped_column(String(8))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
