"""One daily FAQ check of one rep: the two questions picked for them, and what they answered and how it was marked."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class FaqCheckRecord(Base):
    __tablename__ = "faq_check"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    # Set when the rep has answered: the 24 hours before the next check run from here.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Each: faq_id, faq_created_at (where the round robin carries on from), question and correct_answer as they were, then answer, match_percent, mistakes, missing, graded once answered.
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    percent: Mapped[int | None] = mapped_column(Integer)
