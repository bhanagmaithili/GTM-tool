"""The research queues, the Studio runs that fill them, and the settings they run on."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class SourcingAccountRecord(Base):
    """One researched company, once per section. A test run's rows stand apart from the real ones."""

    __tablename__ = "sourcing_accounts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    section: Mapped[str] = mapped_column(String(16))
    motion: Mapped[str] = mapped_column(String(4))
    domain: Mapped[str] = mapped_column(String)
    company_name: Mapped[str] = mapped_column(String)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(24), default="pending_review")
    research: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    research_history: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    source_id: Mapped[str | None] = mapped_column(String)
    channel: Mapped[str | None] = mapped_column(String)
    exa_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    verdict: Mapped[str | None] = mapped_column(String)
    tier: Mapped[str | None] = mapped_column(String)
    icp_fit: Mapped[int | None] = mapped_column(Integer)
    intent: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[str | None] = mapped_column(String)
    lead_package: Mapped[str | None] = mapped_column(String)
    past_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ignore_reason: Mapped[str | None] = mapped_column(String)
    review_after: Mapped[date | None] = mapped_column(Date)
    run_id: Mapped[str | None] = mapped_column(String)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    assigned_ae_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime)
    possible_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    duplicate_of_name: Mapped[str | None] = mapped_column(String)
    routing_notes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    # The account's own review workflow in Studio. "pending": the tick starts it; "none": it never has one.
    review_execution_id: Mapped[str | None] = mapped_column(String)
    review_loop_state: Mapped[str] = mapped_column(String(16), default="none")
    review_loop_error: Mapped[str | None] = mapped_column(Text)
    review_round: Mapped[int] = mapped_column(Integer, default=1)
    last_resubmit_key: Mapped[str | None] = mapped_column(String)
    # Set by intent tracking; the backlog's action items card reads them.
    high_intent: Mapped[bool] = mapped_column(Boolean, default=False)
    high_intent_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    intent_trend: Mapped[str | None] = mapped_column(String)
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    dismissed_reason: Mapped[str | None] = mapped_column(Text)
    backlog_at: Mapped[datetime | None] = mapped_column(DateTime)
    # When the account's owner was written and the AE told. Empty on an assigned row: the tick still has it to do.
    assign_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReviewCommentRecord(Base):
    """One comment on a researched account. A spoken one has no text until it's transcribed."""

    __tablename__ = "review_comments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sourcing_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sourcing_accounts.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(String(8))
    # "comment" asks Studio to look again; "note" sits alongside a decision and is only for people.
    purpose: Mapped[str] = mapped_column(String(8), default="comment")
    text: Mapped[str | None] = mapped_column(Text)
    audio_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_comment_audio.id", ondelete="SET NULL"))
    transcript_status: Mapped[str] = mapped_column(String(8), default="none")
    transcript_error: Mapped[str | None] = mapped_column(Text)
    round: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CommentAudioRecord(Base):
    """A recording. One can back several comments, when spoken over a bulk selection."""

    __tablename__ = "sourcing_comment_audio"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    content_type: Mapped[str] = mapped_column(String)
    size_bytes: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GateAnswerRecord(Base):
    """A reviewer's decision on its way to Studio: saved at once, delivered by the tick, retried until taken."""

    __tablename__ = "studio_gate_answers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sourcing_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sourcing_accounts.id", ondelete="CASCADE"))
    event: Mapped[str] = mapped_column(String(32))
    answer: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)


class SourcingOtherRecord(Base):
    """What a real run ruled out (needs review, non-target, another motion), so it isn't researched again."""

    __tablename__ = "sourcing_others"

    domain: Mapped[str] = mapped_column(String, primary_key=True)
    company_name: Mapped[str] = mapped_column(String, default="")
    verdict: Mapped[str | None] = mapped_column(String)
    motion: Mapped[str | None] = mapped_column(String)
    reason: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(String)
    research: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StudioRunRecord(Base):
    """One Studio run: queued here, started by the tick, polled until it ends."""

    __tablename__ = "studio_run_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_slot: Mapped[str] = mapped_column(String(48))
    workflow_id: Mapped[str | None] = mapped_column(String)
    execution_id: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    section: Mapped[str | None] = mapped_column(String(16))
    motion: Mapped[str | None] = mapped_column(String(4))
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    target_qualified: Mapped[int | None] = mapped_column(Integer)
    max_researched: Mapped[int | None] = mapped_column(Integer)
    max_rounds: Mapped[int | None] = mapped_column(Integer)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime)
    started_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    queued_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime)
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    tokens_or_credits: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    health: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    skipped: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    # What this run was asked (intent checks: which accounts, in which mode), and every account's full result.
    request: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    results: Mapped[list[Any] | None] = mapped_column(JSONB)


class StudioJobSlotRecord(Base):
    """A job the CRM runs in Studio and the ID it runs it with. New rows need no code."""

    __tablename__ = "studio_job_slots"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="workflow")
    studio_id: Mapped[str | None] = mapped_column(String)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule: Mapped[str] = mapped_column(String, default="")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SourcingSettingsRecord(Base):
    """One row: each motion's research parameters, and how long accounts stay excluded."""

    __tablename__ = "sourcing_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    motions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    windows: Mapped[dict[str, Any]] = mapped_column(JSONB)
    intent: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
