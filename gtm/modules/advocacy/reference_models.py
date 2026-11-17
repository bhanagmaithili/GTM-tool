"""The reference pool (D41): customers who may be named as a reference, the requests that ask the Advocacy Agent for one, and the log of every use. Marketing only. An account is only read."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.advocacy.models import _user
from gtm.platform.db import Base


class ReferencePoolRecord(Base):
    """One customer in the pool: who to ask, how to describe them, and how often they have been used. What we may use comes from their 'reference' client permission, not from here."""

    __tablename__ = "advocacy_reference_pool"
    __table_args__ = (Index("ux_advocacy_reference_pool_account", "account_id", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))  # read-only link: a customer account
    status: Mapped[str] = mapped_column(String(12), server_default="in_pool")  # in_pool | paused | retired
    contact_name: Mapped[str | None] = mapped_column(String(200))
    contact_title: Mapped[str | None] = mapped_column(String(200))
    contact_email: Mapped[str | None] = mapped_column(String(320))
    industry: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(60))
    use_cases: Mapped[list] = mapped_column(JSONB, server_default="[]")
    notes: Mapped[str | None] = mapped_column(Text)
    times_used: Mapped[int] = mapped_column(Integer, server_default="0")
    calls_given: Mapped[int] = mapped_column(Integer, server_default="0")
    last_used_on: Mapped[date | None] = mapped_column(Date)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReferenceRequestRecord(Base):
    """A request for a reference for one prospect: what they need, who the agent proposed, who was chosen, the account owner's answer, and whether the call happened."""

    __tablename__ = "advocacy_reference_requests"
    __table_args__ = (Index("ix_advocacy_reference_requests_status", "status", "created_at"), Index("ix_advocacy_reference_requests_owner", "owner_id", "status"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    requested_by_id: Mapped[uuid.UUID | None] = _user()
    for_account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"))  # the prospect the reference is for
    need: Mapped[str] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(60))
    use_case: Mapped[str | None] = mapped_column(String(120))
    # asking_agent | proposed | waiting_owner | approved | declined | call_given | cancelled
    status: Mapped[str] = mapped_column(String(16), server_default="proposed")
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    agent_message: Mapped[str | None] = mapped_column(Text)
    candidates: Mapped[list] = mapped_column(JSONB, server_default="[]")  # [{pool_id, score, why}], validated against the pool when taken in
    pool_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("advocacy_reference_pool.id", ondelete="SET NULL"))  # the one chosen
    owner_id: Mapped[uuid.UUID | None] = _user()  # the reference client's account owner when chosen: the one who approves
    decided_by_id: Mapped[uuid.UUID | None] = _user()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    decision_note: Mapped[str | None] = mapped_column(Text)
    ask_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("advocacy_asks.id", ondelete="SET NULL"))  # the ask logged for the cool-down when the owner approved
    call_meeting_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    call_given_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReferenceUseRecord(Base):
    """One line of the use log: every step a reference went through, by whom, when."""

    __tablename__ = "advocacy_reference_uses"
    __table_args__ = (Index("ix_advocacy_reference_uses_request", "request_id", "created_at"), Index("ix_advocacy_reference_uses_pool", "pool_id", "created_at"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("advocacy_reference_requests.id", ondelete="CASCADE"))
    pool_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("advocacy_reference_pool.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))  # requested | proposed | chosen | approved | declined | call_given | cancelled
    by_id: Mapped[uuid.UUID | None] = _user()
    body: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
