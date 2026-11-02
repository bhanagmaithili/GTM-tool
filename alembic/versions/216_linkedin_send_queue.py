"""LinkedIn sending through Watchtower (spec 36): the queue, each rep's switch, what's been read back, and the rule that emails a rep and Annie when LinkedIn warns them.

Revision ID: 216
Revises: 215

Nothing changes until someone turns it on: the global switch starts off, and every rep starts off. Until then a campaign's LinkedIn steps stay the manual tasks they are today, and the
manual tasks already made stay as they are.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "216"
down_revision = "215"
branch_labels = None
depends_on = None

_PAUSED_EMAIL = """Watchtower has stopped sending LinkedIn steps for {rep} until {until}.

Why: {reason}

Approved steps wait on the queue, and nothing is lost. Before it starts again, {rep} should check LinkedIn for a warning or a restriction.

{url}"""
_NOTES = {
    "ae": "Your LinkedIn steps can now go from your own LinkedIn: you approve each one on Review & send, and Watchtower sends exactly those words, slowly, while your LinkedIn tab is open. It only applies once you've been turned on.",
    "sdr": "Your LinkedIn steps can now go from your own LinkedIn: you approve each one on Review & send, and Watchtower sends exactly those words, slowly, while your LinkedIn tab is open. It only applies once you've been turned on.",
    "admin": "Settings → Agents & Workflows has a new LinkedIn sending card: the kill switch, limits, who's on, and any warnings. It starts off for everyone.",
}
_SIMULATION = "rep-linkedin-sending"


def upgrade() -> None:
    op.create_table(
        "linkedin_send_queue",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("draft_id", UUID(as_uuid=True), sa.ForeignKey("outreach_draft.id", ondelete="CASCADE"), nullable=False),
        sa.Column("campaign_step_id", UUID(as_uuid=True), sa.ForeignKey("sequence_step_runs.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="approved"),
        sa.Column("approved_at", sa.DateTime(), nullable=False),
        sa.Column("approved_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("picked_at", sa.DateTime()),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("detail", sa.Text()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("not_before", sa.DateTime()),
        sa.Column("resolved_profile_url", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_linkedin_send_queue_rep_status", "linkedin_send_queue", ["rep_user_id", "status", "approved_at"])
    op.create_index("ix_linkedin_send_queue_rep_sent", "linkedin_send_queue", ["rep_user_id", "kind", "sent_at"])
    op.create_index("ix_linkedin_send_queue_draft", "linkedin_send_queue", ["draft_id"])
    op.create_index("ix_linkedin_send_queue_contact", "linkedin_send_queue", ["contact_id"])
    op.create_table(
        "linkedin_send_rep",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("mode", sa.String(10), nullable=False, server_default="auto"),
        sa.Column("timezone", sa.String(64)),
        sa.Column("paused_until", sa.DateTime()),
        sa.Column("pause_reason", sa.Text()),
        sa.Column("failures_in_row", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_poll_at", sa.DateTime()),
        sa.Column("last_client", sa.String(100)),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "linkedin_send_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("settings", JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "linkedin_send_event",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("type", sa.String(12), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE")),
        sa.Column("linkedin_url", sa.Text()),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("rep_user_id", "external_id", name="uq_linkedin_send_event_rep_external"),
    )
    op.create_table(
        "linkedin_send_health",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(12), nullable=False),
        sa.Column("detail", sa.Text()),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.drop_constraint("ck_contact_linkedin_link_source", "contact_linkedin_link", type_="check")
    op.create_check_constraint("ck_contact_linkedin_link_source", "contact_linkedin_link", "source IN ('heyreach', 'manual_log', 'import', 'watchtower')")
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
            "VALUES (:id, 'linkedin_paused', 'LinkedIn sending paused', 'linkedin.paused', 145, true, CAST(:recipients AS jsonb), CAST('{}' AS jsonb), 0, 'LinkedIn sending paused for {rep}', :template)"
        ),
        {"id": uuid.uuid4(), "recipients": json.dumps({"owner": True, "emails": ["annie@beacon.li"]}), "template": _PAUSED_EMAIL},
    )
    connection.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, 'v3.9', :at, 'LinkedIn sending through Watchtower', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps([_SIMULATION]), "personas": json.dumps({_SIMULATION: ["ae", "sdr"]})},
    )


def downgrade() -> None:
    op.execute("DELETE FROM release WHERE version = 'v3.9'")
    op.execute("DELETE FROM notification_rules WHERE key = 'linkedin_paused'")
    op.execute("UPDATE contact_linkedin_link SET source = 'manual_log' WHERE source = 'watchtower'")
    op.drop_constraint("ck_contact_linkedin_link_source", "contact_linkedin_link", type_="check")
    op.create_check_constraint("ck_contact_linkedin_link_source", "contact_linkedin_link", "source IN ('heyreach', 'manual_log', 'import')")
    op.drop_table("linkedin_send_health")
    op.drop_table("linkedin_send_event")
    op.drop_table("linkedin_send_settings")
    op.drop_table("linkedin_send_rep")
    op.drop_table("linkedin_send_queue")
