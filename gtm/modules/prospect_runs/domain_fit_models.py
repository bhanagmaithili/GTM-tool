from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class AcceptedEmailDomainRecord(Base):
    """What the AI said about one company and one email domain (R25): the cache of its answers, and the list of the domains it accepted.

    One row per (company, domain), so one answer serves every person on that pair. It is not ``companies.additional_domains``: that list decides
    which account owns people and mail, and this one only stops the "at another company" flag. A person's removal (``removed_at``) is final:
    the pair is never asked or accepted again. A row with no ``asked_at`` came from the backfill sheet, not from a run."""

    __tablename__ = "accepted_email_domains"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    domain: Mapped[str] = mapped_column(String(255))
    verdict: Mapped[str | None] = mapped_column(String(16))  # plausible, not_plausible, unsure; none until the first answer
    confidence: Mapped[str | None] = mapped_column(String(8))  # high, medium, low
    reason: Mapped[str | None] = mapped_column(Text)
    relation: Mapped[str | None] = mapped_column(String(16))  # alias, rebrand, parent, subsidiary, regional, none
    asked_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)  # the hourly cap counts these
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)
    removed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    domains_hash: Mapped[str | None] = mapped_column(String(32))  # the company's own domains when it was asked; a change asks again
    source: Mapped[str | None] = mapped_column(String(16))  # reasoning, or web when the backup agent looked it up; none on rows from before
    web_asked_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)  # when the web backup was asked about this answer; cleared when the first agent is asked again

    __table_args__ = (UniqueConstraint("company_id", "domain", name="uq_accepted_email_domains_pair"),)
