"""The LinkedIn watch list, the posts it and Signado bring in, and the engage items made from them (spec 47.1, 47.3 and 47.8)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.intent.models import IntentSignalRecord  # noqa: F401
from gtm.platform.db import Base


class WatchProfileRecord(Base):
    """A competitor or influencer whose LinkedIn comments Watchtower reads. Never deleted: removing one archives it."""

    __tablename__ = "linkedin_watch_profile"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    profile_url: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(16))
    company: Mapped[str | None] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes: Mapped[str | None] = mapped_column(Text)
    baseline_at: Mapped[datetime] = mapped_column(DateTime)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_status: Mapped[str | None] = mapped_column(Text)
    last_post_url: Mapped[str | None] = mapped_column(Text)
    last_post_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class WatchEventRecord(Base):
    """One change to the watch list, for its history."""

    __tablename__ = "linkedin_watch_event"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    profile_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("linkedin_watch_profile.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class WatchSettingsRecord(Base):
    __tablename__ = "linkedin_watch_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reader_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Off until Rakesh says go (47.10): sorting posts spends Studio credits. The agent's slot is shared with other jobs, so it can't be the switch.
    classify_on: Mapped[bool] = mapped_column(Boolean, default=False)


class PostRecord(Base):
    """One LinkedIn post, once, whoever brought it in."""

    __tablename__ = "linkedin_post"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    post_id: Mapped[str | None] = mapped_column(String(64))
    author_key: Mapped[str | None] = mapped_column(String(64))
    post_url: Mapped[str | None] = mapped_column(Text)
    author_name: Mapped[str | None] = mapped_column(Text)
    author_url: Mapped[str | None] = mapped_column(Text)
    author_headline: Mapped[str | None] = mapped_column(Text)
    author_company: Mapped[str | None] = mapped_column(Text)
    text_snippet: Mapped[str | None] = mapped_column(Text)
    post_age: Mapped[str | None] = mapped_column(String(16))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str | None] = mapped_column(String(24))
    sub_type: Mapped[str | None] = mapped_column(String(40))
    route: Mapped[str | None] = mapped_column(String(16))
    priority: Mapped[int | None] = mapped_column(Integer)
    why: Mapped[str | None] = mapped_column(Text)
    engage_angle: Mapped[str | None] = mapped_column(Text)
    competitor_present: Mapped[bool | None] = mapped_column(Boolean)
    competitor_customer: Mapped[bool | None] = mapped_column(Boolean)
    classified_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Who the author is in the CRM (47.2), looked at once and again if the post waits a day.
    crm_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"))
    crm_status: Mapped[str | None] = mapped_column(String(16))
    crm_deal_stage: Mapped[str | None] = mapped_column(String(32))
    crm_domain: Mapped[str | None] = mapped_column(Text)
    crm_ae: Mapped[str | None] = mapped_column(Text)
    crm_sdr: Mapped[str | None] = mapped_column(Text)
    crm_matched_at: Mapped[datetime | None] = mapped_column(DateTime)
    # What the classifier said beyond the columns above, and where a retry stands.
    seniority: Mapped[str | None] = mapped_column(String(12))
    company_guess: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    classify_attempts: Mapped[int] = mapped_column(Integer, default=0)
    classify_batch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("post_classify_batch.id", ondelete="SET NULL"))
    routed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Sent to Sourcing 3 (47.4), or why it wasn't: recent (the domain went in the last 90 days), known, no_domain, capped.
    sourcing_at: Mapped[datetime | None] = mapped_column(DateTime)
    sourcing_note: Mapped[str | None] = mapped_column(String(16))
    # Test posts only: put away in one click. Nothing is deleted.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)


class ClassifyBatchRecord(Base):
    """Up to 15 posts sent to the Intent Tracking Agent together. The answer comes back on its own, or the posts go back in line."""

    __tablename__ = "post_classify_batch"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    status: Mapped[str] = mapped_column(String(12), default="sent")
    post_count: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)
    answered: Mapped[int | None] = mapped_column(Integer)


class SourcingSendRecord(Base):
    """A domain sent to Sourcing 3, so the daily cap and the once-in-90-days rule count what was sent."""

    __tablename__ = "post_sourcing_send"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    domain: Mapped[str] = mapped_column(Text)
    post_ref: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("linkedin_post.id", ondelete="CASCADE"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    sent_at: Mapped[datetime] = mapped_column(DateTime)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)


class DigestRecord(Base):
    """A weekly Market intel digest as it was sent, so a week is sent once and a test never counts as the week's."""

    __tablename__ = "linkedin_digest"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    week_start: Mapped[date] = mapped_column(Date)
    sent_at: Mapped[datetime] = mapped_column(DateTime)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    body: Mapped[str] = mapped_column(Text)


class EngagementRecord(Base):
    """Someone engaging with a post: a watched competitor or influencer commenting, a Signado lead, or a rep."""

    __tablename__ = "post_engagement"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    post_ref: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("linkedin_post.id", ondelete="CASCADE"))
    who_name: Mapped[str | None] = mapped_column(Text)
    who_url: Mapped[str | None] = mapped_column(Text)
    who_company: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(24))
    comment_snippet: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20))
    watch_profile_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("linkedin_watch_profile.id", ondelete="SET NULL"))
    signal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("intent_signal.id", ondelete="SET NULL"))
    baseline: Mapped[bool] = mapped_column(Boolean, default=False)
    comment_age: Mapped[str | None] = mapped_column(String(16))
    seen_at: Mapped[datetime] = mapped_column(DateTime)


class EngageItemRecord(Base):
    """A post someone at Beacon should engage on, in My day. One confirmed engagement closes it for everyone it was for.

    A Sales Navigator item (spec 48.6) has no post of ours: it points at its intent signal, and it's one person's own.
    """

    __tablename__ = "engage_item"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    post_ref: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("linkedin_post.id", ondelete="CASCADE"))
    signal_ref: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("intent_signal.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    route: Mapped[str] = mapped_column(String(16))
    # Sales or Partnerships (spec 46.4). A new row takes its writer's choice, else the workspace it's made in (gtm.platform.workspace).
    workspace: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(8))
    category: Mapped[str | None] = mapped_column(String(24))
    sub_type: Mapped[str | None] = mapped_column(String(40))
    high_intent: Mapped[bool] = mapped_column(Boolean, default=False)
    deal_risk: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=3)
    why: Mapped[str | None] = mapped_column(Text)
    engage_angle: Mapped[str | None] = mapped_column(Text)
    person_name: Mapped[str | None] = mapped_column(Text)
    person_url: Mapped[str | None] = mapped_column(Text)
    # The person's own LinkedIn page, found by a web search when nothing in the CRM had one (profile_finder, 10 Nov 2026). via: google, exa, crm (already known) or none (searched, nothing sure).
    found_profile_url: Mapped[str | None] = mapped_column(Text)
    found_profile_via: Mapped[str | None] = mapped_column(String(8))
    found_profile_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    closed_how: Mapped[str | None] = mapped_column(String(12))
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
