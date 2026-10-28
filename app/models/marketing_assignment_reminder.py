"""One row per AE/SDR assignment of a Marketing Inbound account, so the CRM can
send a single reminder if the rep has done nothing on the account 24 hours
later. Rows are only ever written for marketing accounts."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


class MarketingAssignmentReminder(SQLModel, table=True):
    __tablename__ = "marketing_assignment_reminders"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    company_id: UUID = Field(foreign_key="companies.id", index=True)
    user_id: UUID = Field(foreign_key="users.id", index=True)
    role: str  # "ae" | "sdr"
    assigned_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    remind_at: datetime = Field(index=True)
    # pending | sent | cancelled
    status: str = Field(default="pending", index=True)
    sent_at: Optional[datetime] = None
    # The lead pickup rule's first stage (the rep's own reminder), before the approvers' alert (migration 163).
    rep_reminded_at: Optional[datetime] = None
    cancelled_reason: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
