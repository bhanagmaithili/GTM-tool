"""One experiment on a motion or channel (CP1e): what we believed, what we changed, for how long, how we measured it, what came out and what we decided."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class ExperimentRecord(Base):
    __tablename__ = "mp_experiment"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    motion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mp_motion.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mp_channel.id", ondelete="SET NULL"), index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text)
    change: Mapped[str | None] = mapped_column(Text)
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    metric: Mapped[str | None] = mapped_column(String(300))
    groups: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")  # [{label, pattern}]: the groups compared, each a landing page path pattern such as /compare/*
    crm_measure: Mapped[str | None] = mapped_column(String(60))  # how the CRM measures it: leads_by_landing_page, or the key of a CRM reader
    result: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[str | None] = mapped_column(String(20))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
