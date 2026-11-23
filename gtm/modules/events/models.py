"""Events people go to, and which companies take part in them (spec section 16)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.deals.models import DealRecord  # noqa: F401
from gtm.modules.sourcing.models import StudioRunRecord  # noqa: F401
from gtm.platform.db import Base


class EventRecord(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String)
    website: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String)
    date_start: Mapped[date | None] = mapped_column(Date)
    date_end: Mapped[date | None] = mapped_column(Date)
    edition_year: Mapped[int | None] = mapped_column(Integer)
    beacon_attending: Mapped[bool] = mapped_column(Boolean, default=False)
    beacon_people: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    last_swept_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("studio_run_log.id", ondelete="SET NULL"))
    # How many days out each pre-event alert has gone (14, 3).
    pre_alerts_sent: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Event foundation (P1). The stage, who owns the event, and what it is expected to cost.
    type: Mapped[str] = mapped_column(String(16), server_default="tradeshow", default="tradeshow")
    status: Mapped[str] = mapped_column(String(16), server_default="Proposed", default="Proposed")
    organiser: Mapped[str | None] = mapped_column(String)
    format: Mapped[str | None] = mapped_column(String(40))  # a free label (Fireside chat, Dinner...): never changes the type or its template
    city: Mapped[str | None] = mapped_column(String)
    booth_options: Mapped[list[Any] | None] = mapped_column(JSONB)
    expected_cost_cents: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), server_default="USD", default="USD")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")
    # Logistics sections marked Not Applicable for this event (travel, booth, goodies, shipments, promotion, onsite): they never count as incomplete.
    logistics_not_applicable: Mapped[list[str]] = mapped_column(ARRAY(String(16)), default=list, server_default="{}")
    stand: Mapped[str | None] = mapped_column(String(80))  # our stand or booth number: the {{event_stand}} merge field
    pass_offer: Mapped[str | None] = mapped_column(Text)  # the pass offer for guests, in words: the {{event_pass_offer}} merge field


class EventStatusHistoryRecord(Base):
    """One stage move of an event (like ``deal_stage_history``)."""

    __tablename__ = "event_status_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    changed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String)
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventApprovalRecord(Base):
    """A request for an event that an ordered chain of approvers answers: a qualification, commercial or finance gate, or a small
    ``expense`` (booth/AV, shipping, gifts, travel) with an amount. ``chain`` is the approvers as they were configured when it was asked."""

    __tablename__ = "event_approvals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="waiting")  # waiting | more_info | approved | rejected | withdrawn
    step: Mapped[int] = mapped_column(Integer, default=0)
    chain: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    mode: Mapped[str] = mapped_column(String(16), server_default="sequence", default="sequence")  # sequence: one after another; all: every step answers, any order
    amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    description: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    vendor: Mapped[str | None] = mapped_column(Text)  # who is paid (organiser, vendor or supplier); empty means the event's organiser
    outcome: Mapped[str | None] = mapped_column(String(20))  # the last approver's word: approve, go, go_with_changes
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventApprovalDecisionRecord(Base):
    __tablename__ = "event_approval_decisions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event_approvals.id", ondelete="CASCADE"), index=True)
    step: Mapped[int] = mapped_column(Integer)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventApprovalActivityRecord(Base):
    """One line of a request's history that is not an answer: a note, a linked document, a change, the ask, an email that was queued. Append-only.
    (Answers and comments from phase 1 stay in ``event_approval_decisions``; the request page merges both lists.)"""

    __tablename__ = "event_approval_activity"
    # One captured email reply per mail message, however often the mailbox is read (see approval_reply).
    __table_args__ = (Index("uq_event_approval_activity_email_reply", sql_text("(ref->>'message_id')"), unique=True, postgresql_where=sql_text("kind = 'email_reply'")),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event_approvals.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # note | comment | document | change | decision | ask | email
    text: Mapped[str | None] = mapped_column(Text)
    ref: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventApprovalDocumentRecord(Base):
    """A document already on the event, linked to a request."""

    __tablename__ = "event_approval_documents"
    __table_args__ = (UniqueConstraint("approval_id", "document_id", name="uq_event_approval_documents_pair"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event_approvals.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event_documents.id", ondelete="CASCADE"), index=True)
    linked_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventDocumentRecord(Base):
    """A file that belongs to an event, kept by reference (a Drive link); the CRM stores no bytes."""

    __tablename__ = "event_documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # quote | agreement | insurance | manual | floorplan | order
    filename: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str | None] = mapped_column(String)
    drive_file_id: Mapped[str | None] = mapped_column(String)
    drive_web_view_link: Mapped[str | None] = mapped_column(Text)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    uploaded_by_name: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventChecklistTemplateRecord(Base):
    __tablename__ = "event_checklist_templates"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(16))
    key: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(Text)
    group: Mapped[str | None] = mapped_column(String)
    offset_days: Mapped[int | None] = mapped_column(Integer)  # days before the event starts that it is due (negative: after)
    owner_function: Mapped[str | None] = mapped_column(String(24))
    required: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    owner_kind: Mapped[str] = mapped_column(String(10), server_default="marketing", default="marketing")  # marketing | sales: which escalation chain chases it
    sort: Mapped[int] = mapped_column(Integer, default=0)
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventChecklistItemRecord(Base):
    __tablename__ = "event_checklist_items"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(16))
    group: Mapped[str | None] = mapped_column(String)
    label: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | done | covered_by_package | to_buy | to_ship | not_needed
    required: Mapped[bool] = mapped_column(Boolean, server_default="false", default=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    organiser_deadline: Mapped[date | None] = mapped_column(Date)
    template_key: Mapped[str | None] = mapped_column(String(64))
    owner_kind: Mapped[str] = mapped_column(String(10), server_default="marketing", default="marketing")
    owner_function: Mapped[str | None] = mapped_column(String(24))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    done_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventChecklistItemHistoryRecord(Base):
    """Append-only: every status change, reassignment, reopen, comment, nudge and escalation on a checklist item. A handoff between Sales and
    Marketing is one ``handoff`` entry per step (from/to owner_kind and owner, with the state), so a later handoff model reuses this."""

    __tablename__ = "event_checklist_item_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event_checklist_items.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # status | reassigned | reopened | comment | nudge | escalation | handoff
    from_value: Mapped[str | None] = mapped_column(String)
    to_value: Mapped[str | None] = mapped_column(String)
    comment: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    source: Mapped[str | None] = mapped_column(String(16))  # user | task | alert | system
    ref: Mapped[str | None] = mapped_column(String)  # an alert's dedup key, so a nudge is written once
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventPayableRecord(Base):
    """Provision only (finance, P7 is held): nothing creates, sends or pays these yet. No payment link, bank detail or invoice number lives here."""

    __tablename__ = "event_payables"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    due_date: Mapped[date | None] = mapped_column(Date)
    agreement_doc_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("event_documents.id", ondelete="SET NULL"))
    external_ref: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | sent | paid | failed
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmation_ref: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")


class EventParticipationRecord(Base):
    __tablename__ = "event_participations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    deal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    edition_year: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(20))
    event_date: Mapped[str | None] = mapped_column(String)
    source_url: Mapped[str | None] = mapped_column(Text)
    matched_on: Mapped[str | None] = mapped_column(String)
    matched_text: Mapped[str | None] = mapped_column(Text)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)
    rejected: Mapped[bool] = mapped_column(Boolean, default=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Who the sweep saw take part (P2, all optional: a company-level row has none). The first person is in the columns, everyone in ``people``.
    person_name: Mapped[str | None] = mapped_column(String)
    title: Mapped[str | None] = mapped_column(String)
    persona: Mapped[str | None] = mapped_column(String)
    motion: Mapped[str | None] = mapped_column(String(8))
    people: Mapped[list | None] = mapped_column(JSONB)
