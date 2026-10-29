"""Leads the LinkedIn sheet automation could not turn into a prospect.

Kept (with the reason) instead of being dropped, so marketing can fix the row
in the sheet and resend it.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class UnprocessedLead(SQLModel, table=True):
    __tablename__ = "unprocessed_leads"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    source: str = Field(default="linkedin_sheet", index=True)
    reason: str = Field(sa_column=Column(Text, nullable=False))
    payload: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    # Set when the same lead is later received successfully.
    resolved_at: Optional[datetime] = Field(default=None, index=True)
