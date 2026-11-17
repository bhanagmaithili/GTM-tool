"""Marketing's community cards: a question seen in a community that someone should answer. Marketing only: an account is only ever read, and nothing is posted from here."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base
from gtm.platform.identity import UserRecord  # noqa: F401  (the foreign keys below resolve through it)


def _user() -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class CommunityCardRecord(Base):
    """One thread to answer: where it is, who asked, the question, a suggested reply, who answers it, and (once answered) the link to the answer."""

    __tablename__ = "community_cards"
    __table_args__ = (Index("ix_community_cards_status", "status", "created_at"), Index("ix_community_cards_answered", "answered_at"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(String(16))
    thread_url: Mapped[str] = mapped_column(Text)
    asked_by_name: Mapped[str | None] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(Text)
    suggested_reply: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = _user()  # who answers it
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"))  # read-only link, optional
    status: Mapped[str] = mapped_column(String(16), server_default="new")
    answer_url: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    answered_by_id: Mapped[uuid.UUID | None] = _user()
    skip_reason: Mapped[str | None] = mapped_column(Text)
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # (a tasks.id: the foreign key is in the migration; tasks are not in this metadata) the owner's Marketing task for it
    # W1: the check that the answer link is live. not_checked (default; never shown as verified), waiting, verified, unverified. Only the Studio answer check sets verified.
    verify_status: Mapped[str] = mapped_column(String(12), server_default="not_checked", default="not_checked")
    verify_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the audit run now checking it (mp_audit_run.id)
    verify_note: Mapped[str | None] = mapped_column(Text)  # why it was not checked, or what the check said
    verify_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    watch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the watch list entry the thread came from (community_watch.id)
    created_by_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
