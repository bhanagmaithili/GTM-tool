"""Budget and approvals (migration 921): the monthly budget by channel, the annual plan it is held against, and the change requests with their comments. The CRM holds the plan and the approval trail only: a change is made by hand in the ad platform and marked done."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class BudgetPlanRecord(Base):
    __tablename__ = "budget_plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fiscal_year: Mapped[str] = mapped_column(String(12), unique=True)  # "FY26-27"
    start_month: Mapped[int] = mapped_column(Integer, default=4)  # the calendar month the year starts in
    annual_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BudgetLineRecord(Base):
    __tablename__ = "budget_lines"
    __table_args__ = (UniqueConstraint("channel", "month", name="uq_budget_lines_channel_month"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(120))
    month: Mapped[str] = mapped_column(String(7))  # "2026-12"
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BudgetRequestRecord(Base):
    __tablename__ = "budget_requests"
    __table_args__ = (Index("ix_budget_requests_status", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(120))
    month: Mapped[str] = mapped_column(String(7))
    from_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))  # the month's budget when the request was written
    to_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft, to_review, sent_back, to_ceo, asked, ready_to_do, rejected, done
    above_plan: Mapped[bool] = mapped_column(Boolean, default=False)  # set when the reviewer approves: the year's budget would pass the annual plan
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    done_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    done_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)


class BudgetCommentRecord(Base):
    __tablename__ = "budget_comments"
    __table_args__ = (Index("ix_budget_comments_request_at", "request_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("budget_requests.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(12), default="comment")  # comment, send_back, approve, question, reject, answer, done
    body: Mapped[str] = mapped_column(Text)
    open: Mapped[bool] = mapped_column(Boolean, default=False)  # a plain comment is open until someone resolves it
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
