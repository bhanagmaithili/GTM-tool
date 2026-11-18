"""Inbound leads and the keys their senders use (migration 165)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class IntegrationKeyRecord(Base):
    __tablename__ = "integration_keys"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    # The marketing channel its leads are filed under, stored as accounts store it: a key, "events:<name>" or "other:<text>".
    channel: Mapped[str] = mapped_column(String(160))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InboundLeadRecord(Base):
    __tablename__ = "inbound_leads"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source: Mapped[str] = mapped_column(String(16))  # "api" (a sender with a key) or "import" (a list someone uploaded)
    channel: Mapped[str | None] = mapped_column(String(160))
    form: Mapped[str | None] = mapped_column(String(200))  # which form, event or list
    external_id: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    first_name: Mapped[str | None] = mapped_column(String(120))
    last_name: Mapped[str | None] = mapped_column(String(120))
    company_name: Mapped[str | None] = mapped_column(String(200))
    domain: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(60))
    country: Mapped[str | None] = mapped_column(String(80))
    message: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Campaign, asset and UTM fields, tidied (migration 521); raw keeps what was sent.
    attribution: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    reason: Mapped[str | None] = mapped_column(Text)
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    prospect_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    key_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("integration_keys.id", ondelete="SET NULL"))
    imported_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Who an accepted lead went to, and why (migration 166): works_account, works_prospects, rotation or chosen.
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    routing_reason: Mapped[str | None] = mapped_column(String(40))
    # Sales or Partnership (migration 533): from the qualifier or a person. NULL = never asked (treated as sales); "unclear" waits for a person.
    side: Mapped[str | None] = mapped_column(String(16))
    motion: Mapped[str | None] = mapped_column(String(8))  # M1, M2, M4 for sales; M3, M5 for partnership
    also_partner: Mapped[bool] = mapped_column(Boolean, default=False)  # a sales lead that could also be a partner
    partner_fit: Mapped[str | None] = mapped_column(String(16))  # strong, possible or weak, for a partnership lead
    side_set_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))  # a person set it
    # How important the lead looks (migration 574): the Marketing Lead Qualifier's A, B or C (from its tier) and why. An unknown value is kept as text; NULL = not said.
    importance: Mapped[str | None] = mapped_column(String(16))
    importance_reason: Mapped[str | None] = mapped_column(Text)
    # An internal address playing a lead (migration 587): runs the whole flow, never sends outside, listed under Tests, left out of every count.
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class LeadActivityRecord(Base):
    """One thing that happened to a lead, in order (migration 487): arrived, qualified, assigned, decided, converted. Kept as long as the lead."""

    __tablename__ = "lead_activity"
    __table_args__ = (Index("ix_lead_activity_lead_at", "lead_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kind: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    agent: Mapped[str | None] = mapped_column(String(60))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class LeadAutomationRecord(Base):
    """One row (migration 488): the switches for lead automation. Every one is OFF until an admin turns it on in Settings."""

    __tablename__ = "lead_automation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    qualify_on: Mapped[bool] = mapped_column(Boolean, default=False)  # leads are sent to the qualification agent as they arrive
    location_on: Mapped[bool] = mapped_column(Boolean, default=False)  # the location lookup (MoltSets, then Exa) is asked for a lead with no country
    auto_accept_on: Mapped[bool] = mapped_column(Boolean, default=False)  # a fit lead is accepted and given an SDR; a non-fit one is marked Not a fit
    chat_post_on: Mapped[bool] = mapped_column(Boolean, default=False)  # the chat post for a new lead (release 4); also needs the space set in Settings
    sequence_on: Mapped[bool] = mapped_column(Boolean, default=False)  # an assigned lead's person becomes a prospect and joins the sequence for its lead type (migration 521)
    unassigned_notice_on: Mapped[bool] = mapped_column(Boolean, default=False)  # the daily "marketing accounts without an SDR" notice to approvers
    partner_route_on: Mapped[bool] = mapped_column(Boolean, default=False)  # a fit partnership lead goes to the partner SDR (migration 533)
    partner_alert_on: Mapped[bool] = mapped_column(Boolean, default=False)  # the 24-hour "no one has acted" alert for partnership leads (migration 533)
    website_webhook_on: Mapped[bool] = mapped_column(Boolean, default=False)  # the Framer webhook route takes deliveries (migration 572); off, it answers 404
    linkedin_relay_on: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # a LinkedIn lead sheet row is also relayed into the lead inbox (migration 592)
    linkedin_pull_on: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # lead form leads are pulled from LinkedIn through the connection (B15-3, migration 725)
    arrival_alert_on: Mapped[bool] = mapped_column(Boolean, default=False)  # a chat post the moment a website lead arrives, before anyone is assigned (migration 572)
    active_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # only leads that arrived after the qualify switch went on are touched
    exa_daily_cap: Mapped[int] = mapped_column(Integer, default=100)
    exa_alert_at: Mapped[int] = mapped_column(Integer, default=80)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LeadSequenceRuleRecord(Base):
    """Which sequence an assigned marketing lead joins (migration 521): the first active rule in position order that matches wins, and a null field matches anything."""

    __tablename__ = "lead_sequence_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    position: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    workspace: Mapped[str | None] = mapped_column(Text)  # sales | partner
    motion: Mapped[str | None] = mapped_column(Text)  # M1..M5
    lead_type: Mapped[str | None] = mapped_column(Text)  # demo_request | event | ad_content
    key_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("integration_keys.id", ondelete="SET NULL"))
    channel_prefix: Mapped[str | None] = mapped_column(Text)
    form_contains: Mapped[str | None] = mapped_column(Text)
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("sequences.id", ondelete="CASCADE"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebsiteWebhookRecord(Base):
    """One row (migration 572): the Framer signing secret, sealed. Never returned, never logged; the hint is its last four characters."""

    __tablename__ = "website_webhook"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    secret: Mapped[str | None] = mapped_column(Text)
    secret_hint: Mapped[str | None] = mapped_column(String(8))
    previous_secret: Mapped[str | None] = mapped_column(Text)  # still accepted until previous_until, so Framer can be changed after the CRM
    previous_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebsiteFormRecord(Base):
    """Which website form is which kind of lead (migration 572): the form key is in the webhook's address."""

    __tablename__ = "website_forms"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace: Mapped[str] = mapped_column(Text, default="sales")
    form_key: Mapped[str] = mapped_column(String(80), unique=True)
    label: Mapped[str] = mapped_column(String(200))
    lead_type: Mapped[str] = mapped_column(String(24))  # demo_request, contact_sales, content_download, event, partnership, other
    channel: Mapped[str | None] = mapped_column(String(160))
    side: Mapped[str] = mapped_column(String(16), default="sales")  # sales | partnership
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="SET NULL"))  # D43-3: a submission also registers the person on this event
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebsiteCaptureRecord(Base):
    """Every signed delivery as it came (migration 572), written and committed before the lead is made, so no lead is lost whatever happens next."""

    __tablename__ = "website_captures"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace: Mapped[str] = mapped_column(Text, default="sales")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    form_key: Mapped[str] = mapped_column(String(80))
    submission_id: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(String(64))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="SET NULL"))
    outcome: Mapped[str] = mapped_column(String(24), default="received")  # received, lead, duplicate, spam, error
    error: Mapped[str | None] = mapped_column(Text)


class LeadFeedRecord(Base):
    """A sheet (or any sender) whose rows are mapped to leads by the CRM: one row per feed, Marketing > Plan > Lead feeds (migration 903)."""

    __tablename__ = "lead_feeds"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    channel: Mapped[str] = mapped_column(String(160))
    key_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("integration_keys.id", ondelete="RESTRICT"))
    sheet_url: Mapped[str | None] = mapped_column(Text)  # a reference only; the CRM never reads the sheet
    column_map: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)  # lead field -> sheet column; a field left out is found by the usual aliases
    form: Mapped[str] = mapped_column(String(200))  # the form or campaign name its leads carry
    dedupe: Mapped[str] = mapped_column(String(24), default="id_else_email_date", server_default="id_else_email_date")
    retire_note: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    key_paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # the feed's switch (not a person) revoked the key
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LeadFeedRowRecord(Base):
    """What became of each row a feed sent: the feed's health."""

    __tablename__ = "lead_feed_rows"
    __table_args__ = (Index("ix_lead_feed_rows_feed_at", "feed_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    feed_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("lead_feeds.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    outcome: Mapped[str] = mapped_column(String(16))  # sent, duplicate, test or rejected
    reason: Mapped[str | None] = mapped_column(Text)
    row_ref: Mapped[str | None] = mapped_column(String(200))  # the row's id or email, to find it in the sheet
