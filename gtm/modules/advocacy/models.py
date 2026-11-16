"""Marketing's client permissions and advocacy asks. Marketing only: no Sales or Partnerships table points here, and an account is only ever read."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ClientPermissionRecord(Base):
    """What a customer has agreed to let us use (a quote, their logo, a case study, a reference), who agreed, until when, and the sign-off that proves it."""

    __tablename__ = "client_permissions"
    __table_args__ = (Index("ix_client_permissions_account", "account_id", "kind"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))  # read-only link: a customer account
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), server_default="requested")
    granted_by_name: Mapped[str | None] = mapped_column(String(200))
    granted_by_title: Mapped[str | None] = mapped_column(String(200))
    scope: Mapped[str | None] = mapped_column(Text)
    granted_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    evidence_url: Mapped[str | None] = mapped_column(Text)  # the sign-off: a link to the file or to the email
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # A change that widens what we may use waits for approval (X-6 f): the proposed values, the steps, and who is next. Until it is approved the fields above stay as they were, so use never widens.
    pending: Mapped[dict | None] = mapped_column(JSONB)
    chain: Mapped[list | None] = mapped_column(JSONB)
    chain_step: Mapped[int] = mapped_column(Integer, server_default="0")
    approver_id: Mapped[uuid.UUID | None] = _user()
    pending_by_id: Mapped[uuid.UUID | None] = _user()
    pending_at: Mapped[datetime | None] = mapped_column(DateTime)


class ClientPermissionEventRecord(Base):
    """One line of a permission's change log: created, or changed with what it was and what it became."""

    __tablename__ = "client_permission_events"
    __table_args__ = (Index("ix_client_permission_events_permission", "permission_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    permission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client_permissions.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AdvocacySettingsRecord(Base):
    """The two rules an admin sets for advocacy work (one row, id 1)."""

    __tablename__ = "advocacy_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_study_needs_signoff: Mapped[bool] = mapped_column(Boolean, server_default="true")
    ask_cooldown_days: Mapped[int] = mapped_column(Integer, server_default="90")  # no new ask to the same customer for this many days after the last one
    updated_by_id: Mapped[uuid.UUID | None] = _user()
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AdvocacyAskRecord(Base):
    """One ask made to a customer (a review, a case study, a reference...), and how it ended. An account is only ever read."""

    __tablename__ = "advocacy_asks"
    __table_args__ = (Index("ix_advocacy_asks_account", "account_id", "asked_on"), Index("ix_advocacy_asks_week", "asked_on"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), server_default="asked")
    asked_by_id: Mapped[uuid.UUID | None] = _user()
    asked_on: Mapped[date] = mapped_column(Date)
    contact_name: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    outcome_note: Mapped[str | None] = mapped_column(Text)
    outcome_on: Mapped[date | None] = mapped_column(Date)
    outcome_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
