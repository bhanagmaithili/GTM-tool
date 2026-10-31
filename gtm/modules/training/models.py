"""Training's records (migration 201). Foreign keys are in the database."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class ReleaseRecord(Base):
    __tablename__ = "release"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version: Mapped[str] = mapped_column(String(16), unique=True)
    released_at: Mapped[datetime] = mapped_column(DateTime)
    title: Mapped[str] = mapped_column(Text)
    notes_by_persona: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    simulation_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    simulation_personas: Mapped[dict[str, list[str]]] = mapped_column(JSONB, default=dict)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    required_by: Mapped[date | None] = mapped_column(Date)


class ReleaseSeenRecord(Base):
    __tablename__ = "release_seen"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    release_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    later_count: Mapped[int] = mapped_column(Integer, default=0)
    last_shown_at: Mapped[datetime | None] = mapped_column(DateTime)


class TrainingProgressRecord(Base):
    __tablename__ = "training_progress"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    simulation_id: Mapped[str] = mapped_column(String(64))
    simulation_version: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(12))
    started_at: Mapped[datetime] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    steps_completed: Mapped[int] = mapped_column(Integer, default=0)
    branches_tried: Mapped[list[str]] = mapped_column(JSONB, default=list)
    wrong_clicks: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
