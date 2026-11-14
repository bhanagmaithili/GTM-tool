"""The Sales Library as the CRM last read it, and what agents may state as fact (spec 33.14 to 33.16, migration 202)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class LibrarySettingsRecord(Base):
    __tablename__ = "sales_library_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    master_link: Mapped[str] = mapped_column(Text)
    # Whose Google access reads it: whoever last set the link or pressed Sync now.
    reader_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    sync_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
    sync_requested_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_sync_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text)
    # The Drive modifiedTime of each sheet at the last sync, so an hourly look that finds no change reads nothing.
    modified_times: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_link_check_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The Library's "Templates" doc: a read-only copy of the active prompts (spec 33.9).
    templates_doc: Mapped[str | None] = mapped_column(Text)
    templates_export_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    templates_exported_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The Partnerships Data room folder (migration 526). Blank means the folder sync is off.
    partner_folder_link: Mapped[str | None] = mapped_column(Text)
    partner_folder_reader_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    partner_folder_sync_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
    partner_folder_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    partner_folder_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    partner_folder_error: Mapped[str | None] = mapped_column(Text)
    partner_folder_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LibraryLogRecord(Base):
    __tablename__ = "sales_library_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    old_link: Mapped[str | None] = mapped_column(Text)
    new_link: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LibraryItemRecord(Base):
    __tablename__ = "sales_library_item"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion: Mapped[str] = mapped_column(String(8))
    tab: Mapped[str] = mapped_column(Text)
    row: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    use: Mapped[str | None] = mapped_column(Text)
    package: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    audience: Mapped[str | None] = mapped_column(Text)
    row_hash: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)
    link_ok: Mapped[bool | None] = mapped_column(Boolean)
    link_checked_at: Mapped[datetime | None] = mapped_column(DateTime)


class ProofPointRecord(Base):
    __tablename__ = "proof_point"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    industry: Mapped[str] = mapped_column(Text)
    client: Mapped[str] = mapped_column(Text)
    use_case: Mapped[str | None] = mapped_column(Text)
    metric: Mapped[str | None] = mapped_column(Text)
    impact: Mapped[str | None] = mapped_column(Text)
    video_name: Mapped[str | None] = mapped_column(Text)
    video_link: Mapped[str | None] = mapped_column(Text)
    row_hash: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)
    link_ok: Mapped[bool | None] = mapped_column(Boolean)
    link_checked_at: Mapped[datetime | None] = mapped_column(DateTime)


class RoiInputRecord(Base):
    """Where each input goes on the ROI template. Cached when the library syncs."""

    __tablename__ = "roi_template_inputs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    template_link: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    tab: Mapped[str] = mapped_column(Text)
    cell: Mapped[str] = mapped_column(String(12))
    unit: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class BeaconFactsRecord(Base):
    """One version of everything agents may state as fact. The newest is the one in use."""

    __tablename__ = "beacon_facts_versions"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    facts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    fx: Mapped[dict[str, float]] = mapped_column(JSONB, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RepTemplateRecord(Base):
    """A rep's own wording for one kind of message (Sales Library > My templates; Rakesh, 12 Nov). ``personalized`` on: the writer follows it for
    that rep. Off: the team's default in Settings > Prompts, as before. It isn't a row of the sheet, so the sync never touches it."""

    __tablename__ = "rep_template"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(60))
    text: Mapped[str] = mapped_column(Text, default="")
    personalized: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
