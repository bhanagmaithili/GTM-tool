"""One person's writing voice (Marketing): samples of how they write and the topics they speak on. Read by the drafting agents; nothing is sent from here."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


class AuthorVoiceRecord(Base):
    __tablename__ = "author_voices"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    topics: Mapped[list] = mapped_column(JSONB, server_default="[]")
    samples: Mapped[list] = mapped_column(JSONB, server_default="[]")  # [{title, text, url}]
    notes: Mapped[str] = mapped_column(Text, server_default="")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
