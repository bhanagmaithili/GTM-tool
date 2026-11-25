"""The foreign key on a suggestion's source is in the database (migration 357), and left out here so this model needs nothing else loaded."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class FaqRecord(Base):
    """One approved question and answer. Only approved ones are ever given to an agent."""

    __tablename__ = "faq"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question: Mapped[str] = mapped_column(String(300))
    answer: Mapped[str] = mapped_column(Text)
    topic: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(10), default="approved")
    # sales, partner or both: a Partnerships draft draws only on partner or both.
    workspace: Mapped[str] = mapped_column(String(12), default="sales")
    product_area: Mapped[str | None] = mapped_column(String(60))
    motion: Mapped[str | None] = mapped_column(String(60))
    persona: Mapped[str | None] = mapped_column(String(60))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # How many drafts an agent reported using it (faq_used), not how many it was offered to.
    use_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    # One entry each time a suggestion was accepted into this FAQ or merged into it: how, kind, source_at, suggested_at, decided_at, by. Kind and dates only, never a name or a link.
    provenance: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")


class FaqSuggestionRecord(Base):
    """A question clients asked more than once and how a rep answered, cleaned of anything that names a person. Pending until an admin accepts or dismisses it."""

    __tablename__ = "faq_suggestion"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question: Mapped[str] = mapped_column(String(300))
    rep_answer: Mapped[str | None] = mapped_column(Text)
    # Up to three real rep answers it came from, cleaned the same way, and why an admin must look closely (price, legal, security, commitment).
    answers: Mapped[list[str] | None] = mapped_column(JSONB)
    review_for: Mapped[list[str] | None] = mapped_column(JSONB)
    workspace: Mapped[str] = mapped_column(String(12), default="sales")
    question_key: Mapped[str] = mapped_column(String(120))
    source_activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    asked_count: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # When the email or call it came from happened.
    source_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Who asked Zippy to add it, and how: kept so an admin can see where it came from. Empty for one the CRM found itself.
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    added_via: Mapped[str | None] = mapped_column(String(20))
