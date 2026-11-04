"""LinkedIn history import (spec 48.3): each rep's imports, the dedupe keys, test results and the opt-out review on a prospect.

Revision ID: 269
Revises: 264
Create Date: 2026-11-04

The switch starts off (linkedin_send_settings.settings.history_enabled). Nothing is imported until an admin turns it on and an
admin or the rep asks for an import.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "269"
down_revision = "264"
branch_labels = None
depends_on = None

VERSION = "v4.30-li-history"
_REPS = (
    "Your past LinkedIn conversations can now come into the CRM. Ask for an import in Settings > Watchtower, or press Import history now "
    "in Watchtower: it reads your latest 100 conversations, slowly and in your working hours, and keeps only those with people already "
    "in the CRM, on their activity and their account's. Nothing else is stored. It creates no tasks or drafts and touches no campaign. "
    "If someone told you they weren't interested, you'll see them under Possible opt-outs to confirm or dismiss."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": (
        "LinkedIn history import is in Settings > Watchtower, switched off to start. Turn it on, then ask for an import for any rep, or a "
        "test import that keeps its results apart for you to look at and clear. Each rep's status shows conversations read, matched, "
        "imported and dropped. Possible opt-outs never set do not contact until someone confirms them."
    ),
}
_SIMULATIONS = {"rep-linkedin-history": ["ae", "sdr"]}


def upgrade() -> None:
    op.create_table(
        "linkedin_history_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("test", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("batches_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("batches_total", sa.Integer(), nullable=True),
        *(sa.Column(name, sa.Integer(), nullable=False, server_default="0") for name in ("conversations", "matched", "unmatched", "imported", "duplicates", "flagged")),
        sa.Column("stop_reason", sa.String(24), nullable=True),
        sa.Column("stop_detail", sa.Text(), nullable=True),
        sa.Column("client", sa.String(100), nullable=True),
        sa.Column("last_at", sa.DateTime(), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_linkedin_history_runs_user", "linkedin_history_runs", ["user_id", "requested_at"])
    op.create_table(
        "linkedin_history_keys",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("test", sa.Boolean(), primary_key=True, server_default=sa.false()),
        sa.Column("activity_id", UUID(as_uuid=True), sa.ForeignKey("activities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "linkedin_history_test_items",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("linkedin_history_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=True),
        sa.Column("person_name", sa.String(200), nullable=True),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("would_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("contacts", sa.Column("optout_review_at", sa.DateTime(), nullable=True))
    op.add_column("contacts", sa.Column("optout_review_text", sa.Text(), nullable=True))
    op.create_index("ix_contacts_optout_review", "contacts", ["optout_review_at"], postgresql_where=sa.text("optout_review_at IS NOT NULL"))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Your LinkedIn history in the CRM', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_contacts_optout_review", table_name="contacts")
    op.drop_column("contacts", "optout_review_text")
    op.drop_column("contacts", "optout_review_at")
    op.drop_table("linkedin_history_test_items")
    op.drop_table("linkedin_history_keys")
    op.drop_index("ix_linkedin_history_runs_user", table_name="linkedin_history_runs")
    op.drop_table("linkedin_history_runs")
