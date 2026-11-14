"""One step of one person's campaign: the words, and whether a rep has approved them (spec 21.5).

The foreign keys are in the database (migration 192), and left out here so this model needs nothing else loaded.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class OutreachDraftRecord(Base):
    __tablename__ = "outreach_draft"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    account_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Sales or Partnerships (spec 46.4). A new row takes its writer's choice, else the workspace it's made in (gtm.platform.workspace).
    workspace: Mapped[str] = mapped_column(String(16))
    # None for a signal touch, which sits outside the schedule.
    step_index: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(20))
    # new | reply, for an email.
    thread: Mapped[str | None] = mapped_column(String(8))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    ps_line: Mapped[str | None] = mapped_column(Text)
    generated_body: Mapped[str | None] = mapped_column(Text)
    # Which prompt and version wrote it (spec 33.9).
    prompt_key: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[int | None] = mapped_column(Integer)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_distance: Mapped[int | None] = mapped_column(Integer)
    inputs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    hold_reason: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime)
    # Send later (6 Nov 2026): the rep approved it for this time or after. Placing never picks a slot before it. Migration 352.
    send_after: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Watchtower 0.3.9: the rep opened LinkedIn from the step, and Watchtower confirmed it from their screen.
    linkedin_clicked_at: Mapped[datetime | None] = mapped_column(DateTime)
    linkedin_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    send_via: Mapped[str | None] = mapped_column(String(16))
    outreach_inbox_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    gmail_message_id: Mapped[str | None] = mapped_column(String(998))
    gmail_thread_id: Mapped[str | None] = mapped_column(String(255))
    # What the next email in this thread answers. Gmail's own id is gmail_message_id.
    rfc_message_id: Mapped[str | None] = mapped_column(String(998))
    # Taken by a worker to send now, so nothing else sends it or cancels it.
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime)
    send_attempts: Mapped[int] = mapped_column(Integer, default=0)
    bounced_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The rep opened Gmail to send it themselves, so the next email from that inbox to this person is it.
    manual_opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Every inbox is full today, so it can wait for tomorrow or be sent by hand.
    capacity_wait: Mapped[bool] = mapped_column(Boolean, default=False)
    # Why an approved email isn't on its way yet.
    send_note: Mapped[str | None] = mapped_column(Text)
    # Where it stands for the rep, and why, in words (spec 40.10).
    delivery_state: Mapped[str | None] = mapped_column(String(16))
    reason_code: Mapped[str | None] = mapped_column(String(40))
    reason_text: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    # A rep pressed Send now (spec 43): it goes within a minute, whatever the time is for the person.
    send_now_at: Mapped[datetime | None] = mapped_column(DateTime)
    send_now_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    heyreach_ref: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(Text)
    # The Studio run writing it now, so it isn't asked for twice.
    drafting_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    needs_refresh: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_with_signal: Mapped[bool] = mapped_column(Boolean, default=False)
    signal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The rep chose this From on the card (spec 49.6), over the one rotation would pick.
    chosen_inbox_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class OutreachInboxRecord(Base):
    """A sending identity on an outreach domain (spec 22.1 and 49.2): its own Google login (kind mailbox), or a send-as alias of the rep's main mailbox (kind alias), which has no tokens of its own. Tokens are sealed, and never leave this module."""

    __tablename__ = "outreach_inbox"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    email: Mapped[str] = mapped_column(String(320))
    kind: Mapped[str] = mapped_column(String(8), default="mailbox", server_default="mailbox")
    # For an alias: the main mailbox (user_email_connections) whose token sends it.
    send_via_mailbox_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # For an alias of an outreach inbox with its own Google login: that inbox (outreach_inbox), whose token sends it. One of the two is set.
    send_via_inbox_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The From address. The same as email.
    send_as_address: Mapped[str | None] = mapped_column(String(320))
    # For an alias: the display name Gmail's sendAs has for it.
    from_name: Mapped[str | None] = mapped_column(String(255))
    alias_verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    domain: Mapped[str] = mapped_column(String(255))
    oauth_refresh_token: Mapped[str | None] = mapped_column(Text)
    oauth_access_token: Mapped[str | None] = mapped_column(Text)
    oauth_access_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    scopes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(12), default="warming")
    warmup_started_at: Mapped[datetime] = mapped_column(DateTime)
    warmup_waived_at: Mapped[datetime | None] = mapped_column(DateTime)
    warmup_waived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Empty: the cap in Settings → Outreach.
    daily_cap: Mapped[int | None] = mapped_column(Integer)
    sent_today: Mapped[int] = mapped_column(Integer, default=0)
    sent_today_manual: Mapped[int] = mapped_column(Integer, default=0)
    counted_on: Mapped[date | None] = mapped_column(Date)
    sent_7d: Mapped[int] = mapped_column(Integer, default=0)
    bounces_7d: Mapped[int] = mapped_column(Integer, default=0)
    # An admin resumed it at this point, so what happened before doesn't pause it straight back.
    health_from: Mapped[datetime | None] = mapped_column(DateTime)
    next_send_at: Mapped[datetime | None] = mapped_column(DateTime)
    paused_reason: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    signature: Mapped[str | None] = mapped_column(Text)
    history_id: Mapped[str | None] = mapped_column(String(32))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class InboxConnectRecord(Base):
    """A connect that's under way: gone once used, so a consent link only works once."""

    __tablename__ = "outreach_inbox_connect"

    state_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    browser_digest: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class SendAttemptRecord(Base):
    """One try at one outbound step, and which client made it (spec 40.10). No step means a message a rep typed, which only has its queue item."""

    __tablename__ = "send_attempt"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    step_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    queue_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(20))
    attempt_no: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    result: Mapped[str] = mapped_column(String(40))
    reason_code: Mapped[str | None] = mapped_column(String(40))
    reason_text: Mapped[str | None] = mapped_column(Text)
    client: Mapped[str | None] = mapped_column(String(100))
    inbox_email: Mapped[str | None] = mapped_column(String(320))
    linkedin_account: Mapped[str | None] = mapped_column(String(255))
    # Sent now by a rep, rather than when the CRM would have sent it (spec 43.3).
    override: Mapped[bool] = mapped_column(Boolean, default=False)
    pressed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ContactLinkedInLinkRecord(Base):
    """Where one rep stands with one contact on LinkedIn (spec 31.12)."""

    __tablename__ = "contact_linkedin_link"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(12))
    connected_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(12))
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class WritingCheckLogRecord(Base):
    """One writing rule an agent's words broke (Settings → Writing rules counts these), by what kind of message it was."""

    __tablename__ = "writing_check_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    message_type: Mapped[str] = mapped_column(String(24))
    rule: Mapped[str] = mapped_column(String(24))
    retried: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class RepStyleNoteRecord(Base):
    """What one rep's edits teach, kept for that rep alone. A ``pair`` is a draft as the agent wrote it and as they sent it. A ``rule`` is one plain line worked out from several pairs,
    ``proposed`` until the rep says OK, then ``active`` (the agent is told) or ``off``."""

    __tablename__ = "rep_style_notes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    message_type: Mapped[str] = mapped_column(String(24))
    kind: Mapped[str] = mapped_column(String(8))
    draft_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # A deal-cycle email's edit, kept the same way: it goes with that draft (the foreign key is in the database, migration 363).
    deal_draft_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    original: Mapped[str | None] = mapped_column(Text)
    final: Mapped[str | None] = mapped_column(Text)
    rule_key: Mapped[str | None] = mapped_column(String(80))
    text: Mapped[str | None] = mapped_column(String(300))
    evidence: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str | None] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class DraftPreviewRecord(Base):
    """What the writer would write for one step and one person, asked for from the sequence editor's preview (Rakesh, 13 Nov). It is not a
    draft: nobody is enrolled, nothing can be approved or sent from it, and the person's history doesn't know it exists. One per rep, step and
    person; asking again replaces it. Its id is what the writer is given in place of a draft's."""

    __tablename__ = "outreach_draft_preview"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    sequence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    step_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    # Where the step sat in the sequence when asked. Saving a draft gives its steps new ids, so this is what finds the preview again afterwards.
    step_number: Mapped[int | None] = mapped_column(Integer)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    # writing, written, or failed (the writer declined or the run failed: ``note`` says why).
    status: Mapped[str] = mapped_column(String(10), default="writing")
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    asked_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class AddressSuggestionRecord(Base):
    """A LinkedIn profile the finder suggested for a prospect whose LinkedIn step has no address (Rakesh, 14 Nov). Made only when a rep presses Find their LinkedIn.

    ``url`` is None when nothing sure was found (``via`` is then "none"). ``status`` is open (waiting for the rep's answer), yes (saved on the prospect), no (the rep said it
    isn't them: never suggested again for that prospect) or kept (the prospect gained an address meanwhile; nothing was replaced). One row is one billed find, so counting rows counts the day's spend."""

    __tablename__ = "outreach_address_suggestion"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    url: Mapped[str | None] = mapped_column(String(500))
    via: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(8), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)


class WaitingAckRecord(Base):
    """Keep waiting (Rakesh, 14 Nov): a rep hid one line of "Not waiting for room" until its reason changes. ``reason_key`` is the reason as it read; when the reason is different the line comes back."""

    __tablename__ = "outreach_waiting_ack"

    enrollment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    reason_key: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime)
