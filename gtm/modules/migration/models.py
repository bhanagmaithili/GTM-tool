"""The migration's own records. Foreign keys are in the database (migration 196)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class MigrationSettingsRecord(Base):
    __tablename__ = "migration_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    snapshot_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    snapshot_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    snapshot_note: Mapped[str | None] = mapped_column(Text)
    # When the folder's import finished or an admin said the sheets are in. Otherwise that's Sunday noon (spec 31.4).
    sheets_in_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Who's running the jobs: a tick holds this while it works, so two never overlap.
    tick_until: Mapped[datetime | None] = mapped_column(DateTime)
    # When a worker last said it's here, so the page can say when none is.
    last_tick_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Pasted on Settings → Migration, sealed, and never sent back.
    heyreach_key_sealed: Mapped[str | None] = mapped_column(Text)
    # One button per kind of Studio job, as each spends something different (spec 31.16).
    intent_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    intent_started_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resourcing_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    resourcing_started_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    prospecting_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    prospecting_started_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Whose accounts wait for Part 2, chosen at Start prospecting, and when they were let go (spec 31.17).
    held_user_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    held_released_at: Mapped[datetime | None] = mapped_column(DateTime)
    held_released_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The Drive folder for M2b, and whose Google account reads it.
    existing_folder_link: Mapped[str | None] = mapped_column(Text)
    existing_reader_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    merge_stop_percent: Mapped[int] = mapped_column(Integer, default=25)
    merge_stop_group: Mapped[int] = mapped_column(Integer, default=5)
    merge_stop_cross_domain: Mapped[bool] = mapped_column(Boolean, default=True)
    drafts_per_rep_per_day: Mapped[int] = mapped_column(Integer, default=30)
    budgets: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class MigrationJobRecord(Base):
    __tablename__ = "migration_job"

    key: Mapped[str] = mapped_column(String(4), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="not_started")
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # The dry run's count report.
    report: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    credits: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Where it's got to, so a long job picks up on the next run.
    cursor: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class MigrationBatchRecord(Base):
    """Everything one go of a job did, which can be undone together."""

    __tablename__ = "migration_batch"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_key: Mapped[str] = mapped_column(String(4))
    label: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open")
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Whose sheet it was. An account waits for this rep's sheet (spec 31.7).
    rep_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime)
    undone_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class MigrationChangeRecord(Base):
    """One row a batch touched, with what it was before."""

    __tablename__ = "migration_change"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    table_name: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(8))
    pk: Mapped[dict[str, Any]] = mapped_column(JSONB)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class MigrationUnmatchedRowRecord(Base):
    """A sheet row whose company isn't in the CRM, for Annie to map or discard (spec 31.4)."""

    __tablename__ = "migration_unmatched_row"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    rep_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    file_name: Mapped[str | None] = mapped_column(Text)
    tab: Mapped[str | None] = mapped_column(Text)
    row_number: Mapped[int | None] = mapped_column(Integer)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime)


class MigrationAccountPlanRecord(Base):
    """What prospecting does for one eligible account (spec 31.7, 31.17): M5 decides, M7 runs."""

    __tablename__ = "migration_account_plan"

    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    mode: Mapped[str] = mapped_column(String(8))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="planned")
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    tries: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    # Annie's call on an older account (spec 31.18).
    revisit_on: Mapped[date | None] = mapped_column(Date)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
