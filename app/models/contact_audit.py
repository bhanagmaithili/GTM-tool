"""ContactAuditLog — who did what to a prospect, and when.

Written by SQLAlchemy mapper events (see app/services/contact_audit.py), so every
write path is covered: the forms, CSV uploads, bulk actions, assignments and
background jobs. There is deliberately NO foreign key on contact_id: the log of
a deleted prospect must survive the delete ("who deleted it?").
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class ContactAuditLog(SQLModel, table=True):
    __tablename__ = "contact_audit_log"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    contact_id: UUID = Field(index=True)
    contact_name: Optional[str] = None
    company_id: Optional[UUID] = Field(default=None, index=True)
    actor_id: Optional[UUID] = Field(default=None, index=True)
    # Kept as text so the entry still reads right if the user is later deleted.
    actor_name: Optional[str] = None
    # added | edited | assigned | status | tags | marketing | deleted | note
    action: str = Field(index=True)
    summary: str = Field(sa_column=Column(Text, nullable=False))
    # [{"field": "phone", "label": "Phone", "from": "...", "to": "..."}]
    changes: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    # How it happened: app | upload | bulk | assignment | marketing | system | backfill
    via: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class ContactAuditLogRead(SQLModel):
    id: UUID
    contact_id: UUID
    contact_name: Optional[str] = None
    actor_id: Optional[UUID] = None
    actor_name: Optional[str] = None
    action: str
    summary: str
    changes: Optional[Any] = None
    via: Optional[str] = None
    created_at: datetime


class ContactAuditNoteCreate(SQLModel):
    note: str
