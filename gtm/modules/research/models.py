from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class ResearchBrief(Base):
    """One research run and the brief it wrote (``content``), with the sources it cites.

    The subject columns reference companies, contacts and meetings in the database (migration 175); meetings has no
    ORM model here, so the mapping leaves the foreign keys to the database.
    """

    __tablename__ = "research_briefs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String)  # account, prospect, call, meeting
    account_id: Mapped[uuid.UUID | None] = mapped_column()
    prospect_id: Mapped[uuid.UUID | None] = mapped_column()
    meeting_id: Mapped[uuid.UUID | None] = mapped_column()
    status: Mapped[str] = mapped_column(String, default="running")
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    model: Mapped[str | None] = mapped_column(String)
    searches: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 5), default=Decimal(0))
    error: Mapped[str | None] = mapped_column(Text)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
