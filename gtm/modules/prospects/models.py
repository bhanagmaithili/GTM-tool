from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class ProspectRecord(Base):
    __tablename__ = "contacts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))
    first_name: Mapped[str] = mapped_column(String)
    last_name: Mapped[str] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    phone: Mapped[str | None] = mapped_column(String)
    title: Mapped[str | None] = mapped_column(String)
    seniority: Mapped[str | None] = mapped_column(String)
    linkedin_url: Mapped[str | None] = mapped_column(String)
    persona: Mapped[str | None] = mapped_column(String)
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    account_status: Mapped[str | None] = mapped_column(String)
    sequence_status: Mapped[str | None] = mapped_column(String)
    call_disposition: Mapped[str | None] = mapped_column(String)
    call_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    linkedin_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    email_last_opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)
