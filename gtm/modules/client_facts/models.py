"""Marketing's approved facts per customer: a number or claim about a customer, its source, and who approved it. Marketing only; an account is only ever read."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, func, text, true
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ClientFactRecord(Base):
    """One fact about a customer ("cut onboarding from 14 to 6 weeks"), with where it came from. Only an approved, unexpired one may be used in content."""

    __tablename__ = "client_facts"
    __table_args__ = (
        Index("ix_client_facts_account", "account_id", "status"),
        Index("uq_client_facts_external_id", "external_id", unique=True, postgresql_where=text("external_id IS NOT NULL")),
        CheckConstraint("account_id IS NOT NULL OR customer_name IS NOT NULL", name="ck_client_facts_customer"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))  # read-only link: any account; empty when the customer is only a typed name
    customer_name: Mapped[str | None] = mapped_column(String(200))  # the customer as typed, when it is not an account in the CRM (a fact has an account or a name, never neither)
    named: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)  # False = anonymised: the customer's name is never printed in a draft or sent to Studio
    anonymised_name: Mapped[str | None] = mapped_column(String(200))  # what stands in for the customer when the fact is anonymised ("a UK payroll and HR software provider"); "a customer" when empty. Never the real name
    external_id: Mapped[str | None] = mapped_column(String(60))  # the ID the statement has in the approved list it was imported from; an import never overwrites a fact that has it
    kind: Mapped[str] = mapped_column(String(16), server_default="number")
    claim: Mapped[str] = mapped_column(String(500))  # what the fact says, in words
    value: Mapped[str | None] = mapped_column(String(200))  # the number or figure itself, as written (no unit maths)
    source_url: Mapped[str | None] = mapped_column(Text)  # where it came from: the customer's email, a call recording, a published page
    status: Mapped[str] = mapped_column(String(16), server_default="draft")
    approver_id: Mapped[uuid.UUID | None] = _user()  # who must approve it; anyone but its author when empty
    approved_by_id: Mapped[uuid.UUID | None] = _user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_on: Mapped[date | None] = mapped_column(Date)
    chain: Mapped[list | None] = mapped_column(JSONB)  # the approval steps copied from the setting when the first approval was tried: [{label, approver_id, role}]
    chain_step: Mapped[int] = mapped_column(server_default="0")  # which step it is on now
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ClientFactEventRecord(Base):
    """One line of a fact's change log: created, changed (what it was and became), approved, reopened for approval, retired."""

    __tablename__ = "client_fact_events"
    __table_args__ = (Index("ix_client_fact_events_fact", "fact_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    fact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client_facts.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
