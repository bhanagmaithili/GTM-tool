from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Computed, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.prospects import phones
from gtm.platform.db import Base


class ProspectRecord(Base):
    """A person at an account (the legacy ``contacts`` table); only the columns this module uses."""

    __tablename__ = "contacts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))
    first_name: Mapped[str] = mapped_column(String)
    last_name: Mapped[str] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    phone: Mapped[str | None] = mapped_column(String)
    additional_phones: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    title: Mapped[str | None] = mapped_column(String)
    seniority: Mapped[str | None] = mapped_column(String)
    linkedin_url: Mapped[str | None] = mapped_column(String)
    persona: Mapped[str | None] = mapped_column(String)
    timezone: Mapped[str | None] = mapped_column(String)
    # Spec 53.6: verified, inferred or fallback (prospects/zone_trust.py). NULL for values from before it.
    timezone_source: Mapped[str | None] = mapped_column(String(12))
    events: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)

    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    assigned_rep_email: Mapped[str | None] = mapped_column(String)
    sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    sdr_name: Mapped[str | None] = mapped_column(String)
    sdr_assigned_at: Mapped[datetime | None] = mapped_column(DateTime)
    # When the current AE or SDR was set to someone new (migration 913, kept by a trigger); NULL: owned before it was recorded.
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime)

    account_status: Mapped[str | None] = mapped_column(String)
    account_status_reason: Mapped[str | None] = mapped_column(Text)
    sequence_status: Mapped[str | None] = mapped_column(String)
    instantly_status: Mapped[str | None] = mapped_column(String)
    outreach_lane: Mapped[str | None] = mapped_column(String)
    call_disposition: Mapped[str | None] = mapped_column(String)
    call_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    linkedin_status: Mapped[str | None] = mapped_column(String)
    linkedin_last_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The LinkedIn conversation with them, from the sender's Watchtower monitor, so Open link lands in it.
    linkedin_thread_url: Mapped[str | None] = mapped_column(Text)
    linkedin_thread_rep_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    email_open_count: Mapped[int] = mapped_column(Integer, default=0)
    email_click_count: Mapped[int] = mapped_column(Integer, default=0)
    email_last_opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    next_followup_at: Mapped[datetime | None] = mapped_column(DateTime)

    conversation_starter: Mapped[str | None] = mapped_column(Text)
    personalization_notes: Mapped[str | None] = mapped_column(Text)
    talking_points: Mapped[Any] = mapped_column(JSONB)

    lead_origin: Mapped[str | None] = mapped_column(String)
    marketing_channel: Mapped[str | None] = mapped_column(String)
    marketing_attribution: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # first touch's campaign / asset / UTM fields (migration 521)
    enrichment_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Where the row came from, kept beside the big enrichment blob so the list's "noise" rule needn't read the blob for every prospect (402).
    enrichment_source: Mapped[str | None] = mapped_column(Text, Computed("enrichment_data ->> 'source'", persisted=True))
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime)

    # Prospecting (spec 20.5).
    buying_role: Mapped[str | None] = mapped_column(String)
    persona_match: Mapped[str | None] = mapped_column(String)
    prospect_status: Mapped[str | None] = mapped_column(String)
    email_grade: Mapped[str | None] = mapped_column(String)
    email_source: Mapped[str | None] = mapped_column(String)
    email_status: Mapped[str] = mapped_column(String, default="unknown")
    phone_type: Mapped[str | None] = mapped_column(String)
    phone_source: Mapped[str | None] = mapped_column(String)
    phone_status: Mapped[str] = mapped_column(String, default="unknown")
    role_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    prospected_at: Mapped[datetime | None] = mapped_column(DateTime)
    # A foreign key in the database (migration 191), left out here so this model needs nothing else loaded.
    prospect_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    rank: Mapped[int | None] = mapped_column(Integer)
    why_this_person: Mapped[str | None] = mapped_column(Text)
    evidence_url: Mapped[str | None] = mapped_column(Text)
    do_not_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    do_not_contact_reason: Mapped[str | None] = mapped_column(Text)
    # A LinkedIn message they sent reads as an opt-out (spec 48.3): for a rep to confirm or dismiss, never do not contact by itself.
    optout_review_at: Mapped[datetime | None] = mapped_column(DateTime)
    optout_review_text: Mapped[str | None] = mapped_column(Text)
    do_not_contact_at: Mapped[datetime | None] = mapped_column(DateTime)
    prospect_suppressed_until: Mapped[date | None] = mapped_column(Date)
    # Spec 51: who decides them when it isn't the account's AE (the rep whose retry found them), and why they were rejected.
    review_owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    rejected_reason: Mapped[str | None] = mapped_column(Text)

    # Migration (spec 31): who this record absorbed, where they've worked, where they came from, and what happened with them before.
    merged_from: Mapped[list[Any] | None] = mapped_column(JSONB)
    migration_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    past_companies: Mapped[list[Any] | None] = mapped_column(JSONB)
    source: Mapped[str | None] = mapped_column(String(32))
    source_detail: Mapped[str | None] = mapped_column(Text)
    cooldown_until: Mapped[date | None] = mapped_column(Date)
    last_touched_at: Mapped[datetime | None] = mapped_column(DateTime)
    touch_count: Mapped[int | None] = mapped_column(Integer)
    last_channel: Mapped[str | None] = mapped_column(String(16))
    history_outcome: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)

    @property
    def name(self) -> str:
        return f"{self.first_name or ''} {self.last_name or ''}".strip()


# Numbers go in E.164 as they're saved (Rakesh, 4 Nov).
phones.listen(ProspectRecord)
