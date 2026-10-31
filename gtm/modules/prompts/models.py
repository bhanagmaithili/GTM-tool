"""A prompt someone has changed (migration 193). The foreign key is in the database, and left out here so this needs nothing else loaded."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class PromptRecord(Base):
    __tablename__ = "prompt_settings"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    instructions: Mapped[str] = mapped_column(Text)
    samples: Mapped[list[str]] = mapped_column(JSONB, default=list)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
