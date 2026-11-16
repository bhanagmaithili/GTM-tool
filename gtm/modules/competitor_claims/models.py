"""Marketing's competitor claims library: a statement we may print about a competitor, with its source and who approved it. Marketing only; nothing here points at a Sales or Partnerships table."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class CompetitorClaimRecord(Base):
    """One competitor statement ("Competitor X charges per seat") in the words it may be printed in, where it was seen, and until when it is safe to use. Only an approved, unexpired one may go into content."""

    __tablename__ = "competitor_claims"
    __table_args__ = (
        Index("ix_competitor_claims_competitor", "competitor", "status"),
        Index("uq_competitor_claims_external_id", "external_id", unique=True, postgresql_where=text("external_id IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    competitor: Mapped[str] = mapped_column(String(200))  # typed once, no CRM account needed
    claim: Mapped[str] = mapped_column(String(500))  # the final wording as it may be printed
    source_url: Mapped[str | None] = mapped_column(Text)  # the page or pricing sheet it was seen on; needed to approve
    evidence: Mapped[str | None] = mapped_column(Text)  # what that page showed, in words
    seen_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date] = mapped_column(Date)  # defaults to six months after seen_on
    external_id: Mapped[str | None] = mapped_column(String(60))  # the ID the statement has in the list it was imported from; an import never overwrites a claim that has it
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    approved_by_id: Mapped[uuid.UUID | None] = _user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CompetitorClaimEventRecord(Base):
    """One line of a claim's change log: created, changed (what it was and became), approved, reopened for approval, retired."""

    __tablename__ = "competitor_claim_events"
    __table_args__ = (Index("ix_competitor_claim_events_claim", "claim_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("competitor_claims.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
