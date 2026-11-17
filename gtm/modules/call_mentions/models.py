"""One mention a call made (migration 800 placeholder). Foreign keys are in the database and left out here so this needs no other module."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class CallMentionRecord(Base):
    """A topic, a competitor or a question from one meeting. Only short strings are kept, never the notes or the quote."""

    __tablename__ = "call_mentions"
    __table_args__ = (UniqueConstraint("meeting_id", "topic", "competitor", "question", name="uq_call_mentions_key"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    meeting_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(16))
    topic: Mapped[str] = mapped_column(String(64), default="")
    competitor: Mapped[str] = mapped_column(String(120), default="")
    question: Mapped[str] = mapped_column(Text, default="")
    meeting_at: Mapped[datetime | None] = mapped_column(DateTime)
    extracted_at: Mapped[datetime] = mapped_column(DateTime)
