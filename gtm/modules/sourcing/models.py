"""The research queues, the Studio runs that fill them, and the settings they run on."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text, event, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, object_session

from gtm.modules.sourcing.vocabulary import PARTNER_SLOT_PREFIX, SHARED_SLOTS
from gtm.platform import workspace
from gtm.platform.db import Base
from gtm.platform.errors import Forbidden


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
    # Annie's Assign SDR (P0, 4 Nov). Written to the account's SDR as soon as there's an account, then stamped.
    assigned_sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sdr_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    possible_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    duplicate_of_name: Mapped[str | None] = mapped_column(String)
    routing_notes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    # Worked out from ``research`` by gtm.modules.sourcing.derive, for filters and sorting.
    category: Mapped[str | None] = mapped_column(String)
    region: Mapped[str | None] = mapped_column(String)
    hq: Mapped[str | None] = mapped_column(String)
    core_sor: Mapped[str | None] = mapped_column(String)
    fit_type: Mapped[str | None] = mapped_column(String)
    money_band: Mapped[str | None] = mapped_column(String)
    money_bar_met: Mapped[bool | None] = mapped_column(Boolean)
    revenue_best_usd: Mapped[float | None] = mapped_column(Numeric(18, 2))
    revenue_best_value: Mapped[str | None] = mapped_column(String)
    revenue_best_source: Mapped[str | None] = mapped_column(String)
    revenue_source_count: Mapped[int] = mapped_column(Integer, default=0)
    ownership: Mapped[str | None] = mapped_column(String)
    owner_or_investors: Mapped[str | None] = mapped_column(String)
    funding_total_usd: Mapped[float | None] = mapped_column(Numeric(18, 2))
    last_round_type: Mapped[str | None] = mapped_column(String)
    last_round_date: Mapped[date | None] = mapped_column(Date)
    employees_best: Mapped[str | None] = mapped_column(String)
    impl_cycle_max_months: Mapped[float | None] = mapped_column(Numeric(6, 1))
    negative_signal_types: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    has_negative_signal: Mapped[bool] = mapped_column(Boolean, default=False)
    has_ps_hiring: Mapped[bool] = mapped_column(Boolean, default=False)
    # The account's own review workflow in Studio. "pending": the tick starts it; "none": it never has one.
    review_execution_id: Mapped[str | None] = mapped_column(String)
    review_loop_state: Mapped[str] = mapped_column(String(16), default="none")
    review_loop_error: Mapped[str | None] = mapped_column(Text)
    review_round: Mapped[int] = mapped_column(Integer, default=1)
    last_resubmit_key: Mapped[str | None] = mapped_column(String)
    resubmitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Set by intent tracking; the backlog's action items card reads them.
    high_intent: Mapped[bool] = mapped_column(Boolean, default=False)
    high_intent_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    intent_trend: Mapped[str | None] = mapped_column(String)
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    dismissed_reason: Mapped[str | None] = mapped_column(Text)
    backlog_at: Mapped[datetime | None] = mapped_column(DateTime)
    prospect_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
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
    # What came back, as Studio sent it, and how to tell the same result arriving twice.
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    output_hash: Mapped[str | None] = mapped_column(String(64))
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # A webhook that didn't answer 200 is tried again at these times, before the run's marked failed_to_start.
    start_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    entity_type: Mapped[str | None] = mapped_column(String(24))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


@event.listens_for(StudioRunRecord, "before_insert")
def _partner_runs_use_partner_agents(_mapper: Any, _connection: Any, run: StudioRunRecord) -> None:
    """A run asked for from Partnerships uses a partner job or a shared one, never a sales agent (spec 46.7)."""
    if workspace.current(object_session(run)) == workspace.PARTNER and not (run.job_slot.startswith(PARTNER_SLOT_PREFIX) or run.job_slot in SHARED_SLOTS):
        raise Forbidden(f"Partnerships doesn't run the sales {run.job_slot} job. Its partner version isn't set up yet.")


# Slots that only work as one kind of Studio job (a workflow has a webhook address, an agent has an ID; a workflow's ID given to an agent call starts nothing).
REQUIRED_SLOT_KIND = {"events.fit_research": "workflow"}
WRONG_KIND_MESSAGE = "This slot needs type Workflow plus the workflow's trigger address (its webhook), not an agent ID."


class StudioJobSlotRecord(Base):
    """A job the CRM runs in Studio and the ID it runs it with. New rows need no code."""

    __tablename__ = "studio_job_slots"

    key: Mapped[str] = mapped_column(String(48), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="workflow")
    studio_id: Mapped[str | None] = mapped_column(String)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule: Mapped[str] = mapped_column(String, default="")
    # A workflow's webhook address holds its own key, so it stays sealed. An agent job uses studio_id.
    webhook_sealed: Mapped[str | None] = mapped_column(Text)
    max_run_minutes: Mapped[int | None] = mapped_column(Integer)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def ready(self) -> bool:
        """On, with what it needs to start: a webhook for a workflow, an ID for an agent. A slot set up as the wrong kind is never ready."""
        if REQUIRED_SLOT_KIND.get(self.key, self.kind) != self.kind:
            return False
        return self.enabled and bool(self.studio_id if self.kind == "agent" else self.webhook_sealed)


class StudioConnectionRecord(Base):
    """One row: the service token Studio answers with, and the key the CRM's agent calls use. All sealed (spec 29.2 and 29.3)."""

    __tablename__ = "studio_connection"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    token_sealed: Mapped[str | None] = mapped_column(Text)
    token_hash: Mapped[str | None] = mapped_column(String(64))
    token_last4: Mapped[str | None] = mapped_column(String(4))
    token_created_at: Mapped[datetime | None] = mapped_column(DateTime)
    token_created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    agent_key_sealed: Mapped[str | None] = mapped_column(Text)
    agent_secret_sealed: Mapped[str | None] = mapped_column(Text)
    agent_user_id: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class SourcingSettingsRecord(Base):
    """One row: each motion's research parameters, and how long accounts stay excluded."""

    __tablename__ = "sourcing_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    motions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    windows: Mapped[dict[str, Any]] = mapped_column(JSONB)
    intent: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    fx_rates: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    salesnav: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    event_sweeps: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Whether a research run is sent the sources' state and its source_results move it (sourcing/source_state.py). Off until an admin turns it on.
    source_state_on: Mapped[bool] = mapped_column(Boolean, default=False)
    # Settings: who a partner account gets as SDR when it has none (empty = nobody). Applied when its AE is picked.
    partner_default_sdr_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
