"""Marketing's expansion records: milestones on customer accounts (go-live, milestone, renewal) and the play card each go-live raises. Marketing only: no Sales or Partnerships table points here, and a deal or an account is only ever read."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ExpansionMilestoneRecord(Base):
    """A dated moment in a customer's life with us. A go-live raises a play card; the others are kept for the record."""

    __tablename__ = "expansion_milestones"
    __table_args__ = (
        Index("ix_expansion_milestones_account", "account_id", "kind"),
        Index("uq_expansion_milestones_deal", "deal_id", "kind", unique=True, postgresql_where="deal_id IS NOT NULL"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))  # read-only link: a customer account
    kind: Mapped[str] = mapped_column(String(16))  # go_live | milestone | renewal
    title: Mapped[str] = mapped_column(String(200))
    happened_on: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date)  # a renewal's date
    notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), server_default="manual")  # manual | closed_won
    deal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the Closed Won deal a closed_won milestone came from: a plain id, never a foreign key into Sales
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ExpansionPlayRecord(Base):
    """The play card a go-live raises: a suggestion to look at expanding this customer, accepted or declined by the Marketing team."""

    __tablename__ = "expansion_plays"
    __table_args__ = (Index("ix_expansion_plays_status", "status", "created_at"), Index("uq_expansion_plays_milestone_trigger", "milestone_id", "trigger", unique=True))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))
    milestone_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("expansion_milestones.id", ondelete="CASCADE"))
    trigger: Mapped[str] = mapped_column(String(24), server_default="go_live")  # what raised it: go_live, or a later moment the daily check found (gtm.modules.expansion.triggers)
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), server_default="proposed")  # proposed | accepted | declined
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the Marketing task that asks someone to look at it
    decided_by_id: Mapped[uuid.UUID | None] = _user()
    decided_on: Mapped[date | None] = mapped_column(Date)
    decision_note: Mapped[str | None] = mapped_column(Text)
    # What accepting made (D42-3): the expansion deal for the account's owner and the draft email waiting on their Review & send. Plain ids, never foreign keys into Sales.
    deal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    draft_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ExpansionEventRecord(Base):
    """One line of the change log, for a milestone or a play: created, changed, accepted, declined."""

    __tablename__ = "expansion_events"
    __table_args__ = (Index("ix_expansion_events_subject", "subject_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    subject_type: Mapped[str] = mapped_column(String(12))  # milestone | play
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ExpansionSettingsRecord(Base):
    """One row (id 1): whether the daily sweep looks for new Closed Won customers by itself. Off until an admin turns it on."""

    __tablename__ = "expansion_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    auto_sync: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # The daily expansion check (D42-1): looks for anniversaries and renewals coming up and raises a play card for each. Off until an admin turns it on.
    daily_check: Mapped[bool] = mapped_column(Boolean, server_default="false")
    updated_by_id: Mapped[uuid.UUID | None] = _user()
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
