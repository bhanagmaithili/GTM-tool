"""One keyword set per planned slot (M-2.8). The slot itself is a content_sequence_runs row (its slot_state, publish_on and brief columns); this table holds only the research set."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)

STATES = ("suggested", "approved", "rejected")


class ContentResearchSetRecord(Base):
    __tablename__ = "content_research_sets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_sequence_runs.id", ondelete="CASCADE"), unique=True)  # one set per slot
    keywords: Mapped[list] = mapped_column(JSONB, server_default="[]")  # [{keyword, impressions, clicks, source}]; source is search_console or hand
    state: Mapped[str] = mapped_column(String(12), server_default="suggested")  # suggested | approved | rejected
    min_impressions: Mapped[int | None] = mapped_column(Integer)  # what the suggestions were filtered with
    suggested_at: Mapped[datetime | None] = mapped_column(DateTime)
    suggested_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
