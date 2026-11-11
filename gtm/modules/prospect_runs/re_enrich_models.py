from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class ReEnrichClaimRecord(Base):
    """One person's place in a re-enrich: claimed by the admin who pressed it, so a second press can't ask the same person again.

    The partial unique index below is the claim: only one queued or running row per person can exist, whoever presses and however many at once.
    A finished row remembers what was found and what is still missing, so a person the providers already said no to isn't paid for again soon."""

    __tablename__ = "re_enrich_claims"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    sequence_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    job_id: Mapped[str] = mapped_column(String(40), index=True)
    claimed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    claimed_by_name: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(12))  # running, done, expired
    asked: Mapped[list[str]] = mapped_column(JSONB, default=list)  # the fields asked for: phone, linkedin
    forced: Mapped[bool] = mapped_column(Boolean, default=False)  # an admin pressed Try again anyway
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    found: Mapped[list[str] | None] = mapped_column(JSONB)
    still_missing: Mapped[list[str] | None] = mapped_column(JSONB)

    __table_args__ = (Index("ux_re_enrich_claims_active", "contact_id", unique=True, postgresql_where=text("status = 'running'")),)

