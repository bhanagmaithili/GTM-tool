"""What the deal cycle keeps on each deal (spec 33, migration 203). Foreign keys are in the database, and left out here so this needs nothing else loaded."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class DealStateRecord(Base):
    """One per deal: the agent's latest read, and where the deal's decisions stand."""

    __tablename__ = "deal_cycle_state"

    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    brief: Mapped[str | None] = mapped_column(Text)
    highlights: Mapped[str | None] = mapped_column(Text)
    attendees: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    brief_at: Mapped[datetime | None] = mapped_column(DateTime)
    assessment: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    assessed_at: Mapped[datetime | None] = mapped_column(DateTime)
    suggested_updates: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    deal_note: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    note_at: Mapped[datetime | None] = mapped_column(DateTime)
    momentum: Mapped[str] = mapped_column(String(12), default="on_track")
    momentum_reason: Mapped[str | None] = mapped_column(Text)
    momentum_at: Mapped[datetime | None] = mapped_column(DateTime)
    watch_flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    prep: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    prep_at: Mapped[datetime | None] = mapped_column(DateTime)
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    alerts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    qualified_status: Mapped[str | None] = mapped_column(String(16))
    qualified_due_at: Mapped[datetime | None] = mapped_column(DateTime)
    qualified_reason: Mapped[str | None] = mapped_column(Text)
    qualified_at: Mapped[datetime | None] = mapped_column(DateTime)
    qualified_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    loss_review: Mapped[str | None] = mapped_column(Text)
    loss_review_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    loss_review_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    drive_folder_id: Mapped[str | None] = mapped_column(Text)
    folder_shared_at: Mapped[datetime | None] = mapped_column(DateTime)
    emails_seen_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_watch_on: Mapped[date | None] = mapped_column(Date)
    # What the last finished watch run was about. The same again means nothing has changed, so no run.
    watched_key: Mapped[str | None] = mapped_column(Text)
    moved_brief_at: Mapped[datetime | None] = mapped_column(DateTime)
    update_asked_at: Mapped[datetime | None] = mapped_column(DateTime)
    update_asked_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # What the owner wrote after being asked. A new ask clears it.
    update_answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    update_answer: Mapped[str | None] = mapped_column(Text)
    loss_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
    # What needs a look at calendars before it can be drafted. The worker has the Google access, and results don't.
    pending_calendar: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DealDraftRecord(Base):
    __tablename__ = "deal_cycle_drafts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    commitment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    drafting_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    prompt_key: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(8), default="email")
    why: Mapped[str | None] = mapped_column(Text)
    sender_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    to_emails: Mapped[list[str]] = mapped_column(JSONB, default=list)
    cc_emails: Mapped[list[str]] = mapped_column(JSONB, default=list)
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    generated_body: Mapped[str | None] = mapped_column(Text)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    removed_attachments: Mapped[list[str] | None] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # what the rep took off: a later run doesn't put it back
    ae_checklist: Mapped[list[str]] = mapped_column(JSONB, default=list)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    thread_id: Mapped[str | None] = mapped_column(Text)
    in_reply_to: Mapped[str | None] = mapped_column(Text)
    invite: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    error: Mapped[str | None] = mapped_column(Text)
    pricing_required: Mapped[bool] = mapped_column(Boolean, default=False)
    pricing_first_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    pricing_first_at: Mapped[datetime | None] = mapped_column(DateTime)
    pricing_approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    pricing_approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The deal's AE saw the SDR's draft (spec 52). It's the SDR's to send.
    acknowledged_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Send later (6 Nov 2026): approved, and goes at this time or after. Migration 352.
    send_after: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Set aside from Review & send (10 Nov 2026): ignored with a reason (it leaves for good), or snoozed to a day with an optional remark (it comes back then).
    ignore_reason: Mapped[str | None] = mapped_column(Text)
    ignored_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ignored_at: Mapped[datetime | None] = mapped_column(DateTime)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime)
    snooze_note: Mapped[str | None] = mapped_column(Text)
    # Cleared by the rep's own activity on the deal (status resolved, 11 Nov 2026): the sentence that says why, the activity, and when.
    resolved_reason: Mapped[str | None] = mapped_column(Text)
    resolved_activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    gmail_message_id: Mapped[str | None] = mapped_column(Text)
    gmail_thread_id: Mapped[str | None] = mapped_column(Text)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime)
    positive_reply: Mapped[bool | None] = mapped_column(Boolean)
    meeting_booked_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The email that did its job from the rep's own mailbox (status sent_gmail); the rep can reopen it (dealcycle.emails).
    cleared_by_activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DealDocumentRecord(Base):
    __tablename__ = "deal_cycle_documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    drafting_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    prompt_key: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(12), default="doc")
    title: Mapped[str] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(Text)
    content_markdown: Mapped[str | None] = mapped_column(Text)
    roi: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    drive_file_id: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    created_modified_time: Mapped[str | None] = mapped_column(Text)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    ae_checklist: Mapped[list[str]] = mapped_column(JSONB, default=list)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    pricing_required: Mapped[bool] = mapped_column(Boolean, default=False)
    pricing_first_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    pricing_first_at: Mapped[datetime | None] = mapped_column(DateTime)
    pricing_approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    pricing_approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Set aside from Review & send (10 Nov 2026): ignored with a reason (it leaves for good), or snoozed to a day with an optional remark (it comes back then).
    ignore_reason: Mapped[str | None] = mapped_column(Text)
    ignored_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ignored_at: Mapped[datetime | None] = mapped_column(DateTime)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime)
    snooze_note: Mapped[str | None] = mapped_column(Text)
    # Cleared by the rep's own activity on the deal (status resolved, 11 Nov 2026): the sentence that says why, the activity, and when.
    resolved_reason: Mapped[str | None] = mapped_column(Text)
    resolved_activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CommitmentRecord(Base):
    __tablename__ = "deal_commitment"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    owner_side: Mapped[str] = mapped_column(String(8))
    owner_contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    text: Mapped[str] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="open")
    reminder_draft_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    done_activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the email that kept it, when one did
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MeetingStateRecord(Base):
    """What the deal cycle has done about one meeting."""

    __tablename__ = "deal_cycle_meetings"

    meeting_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    is_first: Mapped[bool] = mapped_column(Boolean, default=False)
    brief_requested_at: Mapped[datetime | None] = mapped_column(DateTime)
    highlights_sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    evening_refresh_at: Mapped[datetime | None] = mapped_column(DateTime)
    day_before_at: Mapped[datetime | None] = mapped_column(DateTime)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    out_of_office_until: Mapped[date | None] = mapped_column(Date)
    notes_state: Mapped[str] = mapped_column(String(8), default="waiting")
    notes_source: Mapped[str | None] = mapped_column(String(16))
    notes_text: Mapped[str | None] = mapped_column(Text)
    notes_url: Mapped[str | None] = mapped_column(Text)
    notes_found_at: Mapped[datetime | None] = mapped_column(DateTime)
    notes_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    missing_told_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    pending_audio_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReminderRecord(Base):
    """The clock on one item nobody's acted on (spec 33.8). Any action on the item resets it."""

    __tablename__ = "deal_cycle_reminders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    item_type: Mapped[str] = mapped_column(String(16))
    item_id: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(Text)
    pre_meeting: Mapped[bool] = mapped_column(Boolean, default=False)
    clock_from: Mapped[datetime] = mapped_column(DateTime)
    steps_sent: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The email that cleared it, as proof, and how ("draft", "commitment", "answered", "touched").
    resolved_by_activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    resolved_reason: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DealCycleSettingsRecord(Base):
    __tablename__ = "deal_cycle_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    ladder: Mapped[list[int]] = mapped_column(JSONB, default=list)
    john_email: Mapped[str | None] = mapped_column(String)
    rakesh_email: Mapped[str | None] = mapped_column(String)
    # In order. The last one gives the final approval.
    pricing_approvers: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Given edit access to every deal folder, so the files survive staff changes.
    document_editors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    last_watch_on: Mapped[date | None] = mapped_column(Date)
    # The morning the MEDDPICC reminder last went (gtm.modules.meddpicc.digest).
    meddpicc_digest_on: Mapped[date | None] = mapped_column(Date)
    # Nothing from before the deal cycle went live gets reminders or decisions asked of it.
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Admin switch (11 Nov 2026): cards clear themselves on the rep's activity (rep_acted). Off until an admin turns it on, after seeing the sweep's list.
    clear_on_activity: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Admin switch (15 Nov 2026): the morning ownership-health bell and task to the Head of Sales. Off until an admin has seen the first list.
    ownership_flag_on: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
