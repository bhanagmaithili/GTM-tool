"""The deal cycle (spec section 33): state, drafts, documents, commitments, meetings, reminders, its Studio slots and notification rules.

Revision ID: 203
Revises: 202
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "203"
down_revision = "202"
branch_labels = None
depends_on = None

RAKESH = "rakesh@beacon.li"
DEAL_SIMULATIONS = ["deal-brief-and-intro", "deal-replies-reschedule", "deal-after-meeting", "deal-keep-moving", "deal-missing-notes", "admin-prompts"]
PERSONAS = {"deal-brief-and-intro": ["ae", "sdr"], "deal-replies-reschedule": ["sdr", "ae"], "deal-after-meeting": ["ae"], "deal-keep-moving": ["ae"], "deal-missing-notes": ["ae"], "admin-prompts": ["annie", "admin"]}
NOTES = {
    "ae": "The deal assistant now prepares briefs, follow-ups and documents from your meetings. Everything's a draft on the Deal cycle tab of Review & send.",
    "sdr": "Your intro emails and replies before a meeting are drafted on the Deal cycle tab of Review & send.",
    "admin": "Settings has Prompts with versions, Beacon facts and the Sales Library. The Day review lists every slowing and stalled deal.",
    "annie": "Settings has Prompts with versions, Beacon facts and the Sales Library, where you control what agents may say and send.",
}


def _deal_fk() -> sa.ForeignKey:
    return sa.ForeignKey("deals.id", ondelete="CASCADE")


def _user_fk() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def _rule(key: str, name: str, event: str, position: int, *, chat: uuid.UUID | None = None, email: bool = True, recipients: dict | None = None, schedule: dict | None = None, dedupe: int = 0, chat_template: str = "", subject: str = "", template: str = "") -> dict:
    return {
        "id": uuid.uuid4(), "key": key, "name": name, "event": event, "position": position, "chat": chat, "email": email, "recipients": json.dumps(recipients or {}), "schedule": json.dumps(schedule or {}),
        "dedupe": dedupe, "chat_template": chat_template, "subject": subject, "template": template,
    }  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "deal_cycle_state",
        sa.Column("deal_id", UUID(as_uuid=True), _deal_fk(), primary_key=True),
        sa.Column("brief", sa.Text(), nullable=True),
        sa.Column("highlights", sa.Text(), nullable=True),
        sa.Column("brief_at", sa.DateTime(), nullable=True),
        sa.Column("assessment", JSONB(), nullable=True),
        sa.Column("assessed_at", sa.DateTime(), nullable=True),
        sa.Column("suggested_updates", JSONB(), nullable=False, server_default="[]"),
        sa.Column("deal_note", JSONB(), nullable=True),
        sa.Column("note_at", sa.DateTime(), nullable=True),
        sa.Column("momentum", sa.String(12), nullable=False, server_default="on_track"),
        sa.Column("momentum_reason", sa.Text(), nullable=True),
        sa.Column("momentum_at", sa.DateTime(), nullable=True),
        sa.Column("watch_flags", JSONB(), nullable=False, server_default="[]"),
        sa.Column("prep", JSONB(), nullable=True),
        sa.Column("prep_at", sa.DateTime(), nullable=True),
        sa.Column("answers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("alerts", JSONB(), nullable=False, server_default="[]"),
        sa.Column("qualified_status", sa.String(16), nullable=True),
        sa.Column("qualified_due_at", sa.DateTime(), nullable=True),
        sa.Column("qualified_reason", sa.Text(), nullable=True),
        sa.Column("qualified_at", sa.DateTime(), nullable=True),
        sa.Column("qualified_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("loss_review", sa.Text(), nullable=True),
        sa.Column("loss_review_confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("drive_folder_id", sa.Text(), nullable=True),
        sa.Column("emails_seen_until", sa.DateTime(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_watch_on", sa.Date(), nullable=True),
        sa.Column("update_asked_at", sa.DateTime(), nullable=True),
        sa.Column("loss_requested_at", sa.DateTime(), nullable=True),
        sa.Column("pending_calendar", JSONB(), nullable=False, server_default="[]"),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("momentum IN ('on_track', 'slowing', 'stalled')", name="ck_deal_cycle_state_momentum"),
    )
    op.create_index("ix_deal_cycle_state_momentum", "deal_cycle_state", ["momentum"])
    op.create_table(
        "deal_commitment",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("deal_id", UUID(as_uuid=True), _deal_fk(), nullable=False),
        sa.Column("owner_side", sa.String(8), nullable=False),
        sa.Column("owner_contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("reminder_draft_id", UUID(as_uuid=True), nullable=True),
        sa.Column("task_id", UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("owner_side IN ('beacon', 'prospect')", name="ck_deal_commitment_side"),
        sa.CheckConstraint("status IN ('open', 'done', 'dropped')", name="ck_deal_commitment_status"),
    )
    op.create_index("ix_deal_commitment_deal", "deal_commitment", ["deal_id", "status"])
    op.create_table(
        "deal_cycle_drafts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("deal_id", UUID(as_uuid=True), _deal_fk(), nullable=False),
        sa.Column("meeting_id", UUID(as_uuid=True), sa.ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("commitment_id", UUID(as_uuid=True), sa.ForeignKey("deal_commitment.id", ondelete="SET NULL"), nullable=True),
        sa.Column("run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("drafting_run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("prompt_key", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(8), nullable=False, server_default="email"),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("sender_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("to_emails", JSONB(), nullable=False, server_default="[]"),
        sa.Column("cc_emails", JSONB(), nullable=False, server_default="[]"),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("generated_body", sa.Text(), nullable=True),
        sa.Column("edited", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("attachments", JSONB(), nullable=False, server_default="[]"),
        sa.Column("ae_checklist", JSONB(), nullable=False, server_default="[]"),
        sa.Column("flags", JSONB(), nullable=False, server_default="[]"),
        sa.Column("thread_id", sa.Text(), nullable=True),
        sa.Column("in_reply_to", sa.Text(), nullable=True),
        sa.Column("invite", JSONB(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("pricing_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pricing_approved_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("pricing_approved_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("gmail_message_id", sa.Text(), nullable=True),
        sa.Column("gmail_thread_id", sa.Text(), nullable=True),
        sa.Column("replied_at", sa.DateTime(), nullable=True),
        sa.Column("positive_reply", sa.Boolean(), nullable=True),
        sa.Column("meeting_booked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('draft', 'needs_pricing', 'approved', 'sending', 'sent', 'skipped', 'failed')", name="ck_deal_cycle_drafts_status"),
    )
    op.create_index("ix_deal_cycle_drafts_deal", "deal_cycle_drafts", ["deal_id", "status"])
    op.create_index("ix_deal_cycle_drafts_sender", "deal_cycle_drafts", ["sender_id", "status"])
    op.create_index("ix_deal_cycle_drafts_prompt", "deal_cycle_drafts", ["prompt_key", "prompt_version"])
    op.create_table(
        "deal_cycle_documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("deal_id", UUID(as_uuid=True), _deal_fk(), nullable=False),
        sa.Column("run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("drafting_run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("prompt_key", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(12), nullable=False, server_default="doc"),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("content_markdown", sa.Text(), nullable=True),
        sa.Column("roi", JSONB(), nullable=True),
        sa.Column("owner_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("drive_file_id", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("created_modified_time", sa.Text(), nullable=True),
        sa.Column("edited", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("edit_checked_at", sa.DateTime(), nullable=True),
        sa.Column("ae_checklist", JSONB(), nullable=False, server_default="[]"),
        sa.Column("flags", JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("pricing_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("pricing_approved_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("pricing_approved_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_deal_cycle_documents_deal", "deal_cycle_documents", ["deal_id", "status"])
    op.create_table(
        "deal_cycle_meetings",
        sa.Column("meeting_id", UUID(as_uuid=True), sa.ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("deal_id", UUID(as_uuid=True), _deal_fk(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("is_first", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("brief_requested_at", sa.DateTime(), nullable=True),
        sa.Column("highlights_sent_at", sa.DateTime(), nullable=True),
        sa.Column("evening_refresh_at", sa.DateTime(), nullable=True),
        sa.Column("day_before_at", sa.DateTime(), nullable=True),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
        sa.Column("out_of_office_until", sa.Date(), nullable=True),
        sa.Column("notes_state", sa.String(8), nullable=False, server_default="waiting"),
        sa.Column("notes_source", sa.String(16), nullable=True),
        sa.Column("notes_text", sa.Text(), nullable=True),
        sa.Column("notes_url", sa.Text(), nullable=True),
        sa.Column("notes_found_at", sa.DateTime(), nullable=True),
        sa.Column("notes_checked_at", sa.DateTime(), nullable=True),
        sa.Column("missing_told_at", sa.DateTime(), nullable=True),
        sa.Column("ended_run_at", sa.DateTime(), nullable=True),
        sa.Column("pending_audio_id", UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_deal_cycle_meetings_deal", "deal_cycle_meetings", ["deal_id"])
    op.create_index("ix_deal_cycle_meetings_notes", "deal_cycle_meetings", ["notes_state", "ends_at"])
    op.create_table(
        "deal_cycle_reminders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("deal_id", UUID(as_uuid=True), _deal_fk(), nullable=False),
        sa.Column("item_type", sa.String(16), nullable=False),
        sa.Column("item_id", sa.String(64), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("pre_meeting", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("clock_from", sa.DateTime(), nullable=False),
        sa.Column("steps_sent", JSONB(), nullable=False, server_default="[]"),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("uq_deal_cycle_reminders_open", "deal_cycle_reminders", ["item_type", "item_id"], unique=True, postgresql_where=sa.text("resolved_at IS NULL"))
    op.create_table(
        "deal_cycle_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ladder", JSONB(), nullable=False, server_default="[1, 3, 5, 7, 10]"),
        sa.Column("john_email", sa.String(), nullable=True),
        sa.Column("rakesh_email", sa.String(), nullable=True),
        sa.Column("pricing_approvers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("last_watch_on", sa.Date(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("deal_stage_note", sa.Column("moved_by", sa.String(8), nullable=False, server_default="rep"))
    connection = op.get_bind()
    john = connection.execute(sa.text("SELECT email FROM users WHERE is_active AND lower(name) LIKE 'john%' ORDER BY email LIMIT 1")).scalar()
    annie = connection.execute(sa.text("SELECT email FROM users WHERE is_active AND (lower(email) = 'annie@beacon.li' OR lower(name) LIKE 'annie%') ORDER BY email LIMIT 1")).scalar()
    connection.execute(
        sa.text("INSERT INTO deal_cycle_settings (id, john_email, rakesh_email, pricing_approvers) VALUES (1, :john, :rakesh, CAST(:approvers AS jsonb))"),
        {"john": john, "rakesh": RAKESH, "approvers": json.dumps([email for email in (john, RAKESH) if email])},
    )
    # A webhook is for someone to paste. Until then the space is switched on but says it has none.
    space = uuid.uuid4()
    connection.execute(sa.text("INSERT INTO notification_chat_spaces (id, key, name, enabled) VALUES (:id, 'ae_daily_briefing', 'AE daily briefing', true)"), {"id": space})
    connection.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('deal_cycle', 'workflow', NULL, true, '') ON CONFLICT (key) DO NOTHING"))
    connection.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('deal_cycle.single', 'agent', NULL, true, '') ON CONFLICT (key) DO NOTHING"))
    leaders = {"emails": [email for email in (RAKESH, john) if email]}
    rules = [
        _rule("deal_highlights", "Meeting highlights", "deal.highlights", 190, chat=space, recipients={"owner": True}, dedupe=0, chat_template="{highlights}\n\nFull brief: {url}", subject="Highlights: {meeting}", template="{highlights}\n\nFull brief: {url}"),
        _rule("deal_nudge", "Deal cycle reminder", "deal.nudge", 200, recipients={"owner": True}, subject="{title}", template="{body}\n\n{url}"),
        _rule("deal_escalation", "Deal cycle escalation", "deal.escalation", 210, recipients={"owner": True}, subject="Escalation: {deal}", template="{body}\n\n{url}"),
        _rule("deal_day_review", "Day review", "deal.day_review", 220, recipients=leaders, schedule={"time": "07:30", "timezone": "America/Los_Angeles"}, subject="Day review: {count} deals need a look", template="{body}\n\n{url}"),
        _rule("library_links", "Sales Library links to fix", "library.links", 230, recipients={"emails": [email for email in (annie,) if email]}, schedule={"time": "08:00", "timezone": "America/Los_Angeles"}, subject="Sales Library: {count} links to fix", template="{links}\n\n{url}"),
    ]  # fmt: skip
    for rule in rules:
        connection.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, position, chat_space_id, send_email, recipients, schedule, dedupe_hours, chat_template, email_subject, email_template) "
                "VALUES (:id, :key, :name, :event, :position, :chat, :email, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), :dedupe, :chat_template, :subject, :template)"
            ),
            rule,
        )
    for version, title, day in (("v2.6", "The deal cycle", date(2026, 11, 3)), ("v3.0", "ROI on the template, before and after docs, domain proof", date(2026, 11, 3))):
        ids = DEAL_SIMULATIONS if version == "v2.6" else ["deal-after-meeting"]
        connection.execute(
            sa.text(
                "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
                "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
            ),
            {"id": uuid.uuid4(), "version": version, "at": datetime(day.year, day.month, day.day), "title": title, "notes": json.dumps(NOTES), "ids": json.dumps(ids), "personas": json.dumps({key: PERSONAS[key] for key in ids})},
        )


def downgrade() -> None:
    op.execute("DELETE FROM release WHERE version IN ('v2.6', 'v3.0')")
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key IN ('deal_highlights', 'deal_nudge', 'deal_escalation', 'deal_day_review', 'library_links'))")
    op.execute("DELETE FROM notification_rules WHERE key IN ('deal_highlights', 'deal_nudge', 'deal_escalation', 'deal_day_review', 'library_links')")
    op.execute("DELETE FROM notification_chat_spaces WHERE key = 'ae_daily_briefing'")
    op.execute("DELETE FROM studio_job_slots WHERE key IN ('deal_cycle', 'deal_cycle.single')")
    op.drop_column("deal_stage_note", "moved_by")
    op.drop_table("deal_cycle_settings")
    op.drop_index("uq_deal_cycle_reminders_open", table_name="deal_cycle_reminders")
    op.drop_table("deal_cycle_reminders")
    op.drop_table("deal_cycle_meetings")
    op.drop_table("deal_cycle_documents")
    op.drop_table("deal_cycle_drafts")
    op.drop_table("deal_commitment")
    op.drop_table("deal_cycle_state")
