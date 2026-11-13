"""What a rep's reads taught the CRM about who is who (Rakesh, 12 Nov 2026). Addresses and ids only, except an OPEN suggestion, which keeps the name, headline and company the read showed until the rep answers (13 Nov)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class LinkedInLearnedAddressRecord(Base):
    """An address a rep's read showed for a prospect that is not their public /in/ page: a member id, a Sales Navigator lead, or a changed slug. Matched by from then on."""

    __tablename__ = "linkedin_learned_address"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    address_key: Mapped[str] = mapped_column(Text)  # person_key of the address: lower-case /in/... or /sales/lead/...
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(12))  # member_id, sales_nav or slug_change
    created_at: Mapped[datetime] = mapped_column(DateTime)


class LinkedInSuggestionRecord(Base):
    """A read row that may be this prospect, for the rep to confirm in one click on their catch-up card: yes saves the address, no is final for the pair."""

    __tablename__ = "linkedin_suggestion"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    address_key: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(10))  # invite, connected or message: what the read showed
    seen_on: Mapped[date | None] = mapped_column(Date)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(8), default="pending")  # pending, yes or no
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    read_name: Mapped[str | None] = mapped_column(String(200))  # what the read showed; kept only while the suggestion is pending, cleared on Yes or No
    read_headline: Mapped[str | None] = mapped_column(String(200))
    read_company: Mapped[str | None] = mapped_column(String(200))
