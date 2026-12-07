"""Email replies (migration 923): every reply the CRM read to an email it sent, sorted by our own rules into a bounce, an automatic reply or a real reply, with what was done about it. A reply is kept once (its Gmail message id)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class EmailReplyRecord(Base):
    __tablename__ = "email_replies"
    __table_args__ = (Index("ix_email_replies_state_owner", "state", "owner_id"), Index("ix_email_replies_from", "from_email"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id: Mapped[str] = mapped_column(String(300), unique=True)  # the Gmail message id (or the Brevo event id): one reply never makes two rows or two leads
    thread_id: Mapped[str | None] = mapped_column(String(200))
    mailbox_kind: Mapped[str] = mapped_column(String(8))  # sdr, ae, mass or abm: what kind of email started the thread
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))  # the owner of the email that started the thread
    from_email: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(Text)
    answered_subject: Mapped[str | None] = mapped_column(Text)  # the email it answered
    preview: Mapped[str | None] = mapped_column(Text)  # the first two lines of the new text
    body: Mapped[str | None] = mapped_column(Text)  # the new text only: the quoted earlier email and the signature are cut off
    received_at: Mapped[datetime] = mapped_column(DateTime)
    verdict: Mapped[str] = mapped_column(String(8))  # bounce, auto or real: the first check that matched decides
    kind: Mapped[str] = mapped_column(String(20))  # hard_bounce, soft_bounce, our_side, ooo, ooo_other, left_company, auto_other, or the label of a real reply
    label: Mapped[str | None] = mapped_column(String(20))  # a real reply's label: interested, meeting, question, not_now, not_interested, remove, wrong_person, unclear
    original_label: Mapped[str | None] = mapped_column(String(20))  # what the labeller said, kept when a person changes it
    labelled_by: Mapped[str | None] = mapped_column(String(8))  # rules, ai or person
    confidence: Mapped[int | None] = mapped_column(Integer)  # 0 to 100
    basis: Mapped[str | None] = mapped_column(Text)  # the sentence the label rests on
    away_until: Mapped[date | None] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(10), default="placed")  # placed (nothing to decide), to_sort, lead_made, not_lead
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="SET NULL"))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    reason: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)  # what the CRM did, in words
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
