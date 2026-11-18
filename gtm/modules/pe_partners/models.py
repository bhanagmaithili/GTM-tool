"""PE operating partners (Marketing, lane 2 row 33): the people at private-equity firms we keep warm, and a log of each monthly touch. Marketing only; people enter every row, nothing is seeded or sent."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class PePartnerRecord(Base):
    """One operating partner at one firm. ``company_id`` links the firm's CRM account when there is one; ``owner_id`` is left empty until a person is named."""

    __tablename__ = "marketing_pe_partners"
    __table_args__ = (Index("ix_pe_partners_firm", "firm", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    owner_id: Mapped[uuid.UUID | None] = _user()
    notes: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)  # "removed" rows are archived, never deleted
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PeTouchRecord(Base):
    """One touch: the day, who made it, and what was said. Entered by a person; the CRM sends nothing."""

    __tablename__ = "marketing_pe_touches"
    __table_args__ = (Index("ix_pe_touches_partner", "partner_id", "touched_on"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    partner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("marketing_pe_partners.id", ondelete="CASCADE"))
    touched_on: Mapped[date] = mapped_column(Date)
    by_id: Mapped[uuid.UUID | None] = _user()
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
