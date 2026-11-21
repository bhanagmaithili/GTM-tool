"""Marketing content sequences: a repeating content job (a weekly post, a monthly newsletter) as steps, and one run per period. Marketing only: no Sales or Partnerships table points here."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ContentSequenceRecord(Base):
    __tablename__ = "content_sequences"
    __table_args__ = (Index("ix_content_sequences_status", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    channel: Mapped[str | None] = mapped_column(String(120))
    program: Mapped[str | None] = mapped_column(String(80))
    theme_request: Mapped[str | None] = mapped_column(Text)  # what the first (theme) task asks the person for; the task has its standard wording when empty
    persona: Mapped[str | None] = mapped_column(String(300))  # who the content is for, in words; goes to the Brief agent instead of its default audience when set
    motion: Mapped[str | None] = mapped_column(String(120))  # the marketing motion letter A to E and the audience ("B - SI partner leads"); goes to the Brief agent instead of "unknown" when set
    piece_kind: Mapped[str] = mapped_column(String(32), server_default="post")  # the kind of content piece each run starts
    rhythm: Mapped[str] = mapped_column(String(10), server_default="weekly")  # weekly | monthly | custom
    interval_days: Mapped[int | None] = mapped_column(Integer)  # custom rhythm only
    start_date: Mapped[date] = mapped_column(Date)  # the first period starts here; later ones follow the rhythm
    status: Mapped[str] = mapped_column(String(20), server_default="draft")  # draft | awaiting_approval | approved | paused
    owner_id: Mapped[uuid.UUID | None] = _user()
    approver_id: Mapped[uuid.UUID | None] = _user()
    approver_role: Mapped[str | None] = mapped_column(String(20))  # product | client | named_answerer: the approver is whoever holds this role when it is sent for approval
    second_approver_id: Mapped[uuid.UUID | None] = _user()  # optional second approval, after the first
    second_approver_role: Mapped[str | None] = mapped_column(String(20))
    approval_stage: Mapped[int] = mapped_column(Integer, server_default="0")  # 0 = waiting for the approver, 1 = the approver is done and the second approver is next
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by_id: Mapped[uuid.UUID | None] = _user()
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ContentStepRecord(Base):
    __tablename__ = "content_sequence_steps"
    __table_args__ = (UniqueConstraint("sequence_id", "position", name="uq_content_step_position"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sequence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_sequences.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # theme_request | agent | review | approve | publish (measure comes later)
    label: Mapped[str | None] = mapped_column(String(200))
    user_id: Mapped[uuid.UUID | None] = _user()  # who does it; the sequence's owner when empty
    offset_days: Mapped[int] = mapped_column(Integer, server_default="0")  # days after the period starts
    channel: Mapped[str | None] = mapped_column(String(120))  # the step's own channel; the sequence's when empty
    approver_id: Mapped[uuid.UUID | None] = _user()  # an 'approve' step only: who approves; the sequence's approver when empty
    agent: Mapped[str | None] = mapped_column(String(24))  # an 'agent' step only: pipeline | sequence_run (the Studio agent that drafts it); empty = a person drafts it


class ContentRunRecord(Base):
    """One period of one sequence: made once (unique), holds what the theme step collected and points at the manual content piece the run started."""

    __tablename__ = "content_sequence_runs"
    __table_args__ = (
        UniqueConstraint("sequence_id", "period_start", name="uq_content_run_period"),
        Index("uq_content_run_channel_slot", "channel_key", "publish_on", unique=True, postgresql_where=text("sequence_id IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    sequence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_sequences.id", ondelete="CASCADE"))  # NULL for a slot made from a new-flow channel's own template (channel_key says which channel)
    channel_key: Mapped[str | None] = mapped_column(String(160), index=True)  # the channel's normalised name, only on a run with no sequence
    period_start: Mapped[date] = mapped_column(Date)
    theme: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    references: Mapped[str | None] = mapped_column(Text)
    piece_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_pieces.id", ondelete="SET NULL"))
    agent_state: Mapped[str | None] = mapped_column(String(20))  # waiting | queued | drafted | failed | needs_attention | package_queued | packaged | package_failed (empty = a person drafts it)
    agent_message: Mapped[str | None] = mapped_column(Text)  # what the agent is doing, or why it didn't, in plain words
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the Studio run that drafted it
    package: Mapped[dict | None] = mapped_column(JSONB)  # what the pipeline's package call returned, once the piece was approved
    agent_piece_ids: Mapped[list] = mapped_column(JSONB, server_default="[]")  # every piece the agent made (the sequence agent makes up to 5)
    slot_state: Mapped[str | None] = mapped_column(String(12))  # Content > Plan: to_plan | in_queue | triggered. NULL for every run made by the runner (the old flow is unchanged)
    publish_on: Mapped[date | None] = mapped_column(Date)  # a slot's publish date
    brief: Mapped[dict | None] = mapped_column(JSONB)  # a slot's brief: topic, keyword set, reader, angle, call to action, proof points, notes
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ContentRunStepRecord(Base):
    """One step of ONE run: a copy of the channel's template step taken when the run was made (Phase 1 track H). Only runs made on a channel with the new flow ON have rows; a run with none reads the sequence's own steps, exactly as before.
    The copy carries the run's own order, on/off and label, so editing the template later never changes a run that already exists. "Done" is not stored: it is still worked out from the piece, the run and its tasks."""

    __tablename__ = "content_run_steps"
    __table_args__ = (UniqueConstraint("run_id", "position", name="uq_content_run_step_position"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the template step this was copied from (no foreign key: editing the template later never touches a run). Its task stays keyed content_run:<run>:<step_id>, as for every run, so every reader of that key keeps working
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_sequence_runs.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)  # the run's own order, 0 first (switched-off steps keep their place)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    kind: Mapped[str] = mapped_column(String(20))
    label: Mapped[str | None] = mapped_column(String(200))
    user_id: Mapped[uuid.UUID | None] = _user()
    offset_days: Mapped[int] = mapped_column(Integer, server_default="0")
    channel: Mapped[str | None] = mapped_column(String(120))
    approver_id: Mapped[uuid.UUID | None] = _user()
    agent: Mapped[str | None] = mapped_column(String(24))
