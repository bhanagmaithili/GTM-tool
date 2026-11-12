"""The closed loop between the CRM page and Watchtower (12 Nov 2026): one row per step the page told Watchtower to look for, with a time for each hop.
Ids, an address and times only: never message text. The step's own linkedin_confirmed_at stays the one confirmed fact; confirmed_at here mirrors it."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

LIVE = ("sent", "acked", "observed")


class LinkedInExpectationRecord(Base):
    __tablename__ = "linkedin_expectation"
    __table_args__ = (Index("ux_linkedin_expectation_live", "draft_id", unique=True, postgresql_where=text("status in ('sent','acked','observed')")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10))  # connect or message
    address_key: Mapped[str] = mapped_column(Text)  # person_key: lower-case /in/... or /sales/lead/...
    status: Mapped[str] = mapped_column(String(12))  # sent, acked, observed, confirmed, closed, expired, unreachable
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    acked_at: Mapped[datetime | None] = mapped_column(DateTime)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    observed_source: Mapped[str | None] = mapped_column(String(24))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
