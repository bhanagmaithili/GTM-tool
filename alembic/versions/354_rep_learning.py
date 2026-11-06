"""Per-rep learning: what a rep's edits teach, kept for that rep alone, and its What's new (6 Nov).

Revision ID: 354
Revises: 356
Create Date: 2026-11-06

Adds rep_style_notes (kept edits and the plain rules worked out from them) and a What's new row. No existing table changes. A kept edit goes with its draft (ON DELETE CASCADE), so deleting a prospect, whose drafts go with them, deletes what was kept from them. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "354"
down_revision = "356"
branch_labels = None
depends_on = None

VERSION = "v4.61-learning"
_REP = "The CRM now learns from how you edit drafts. Each night it looks for habits in your own edits, such as a kind of sentence you keep cutting or em dashes you take out, and proposes them as plain rules. Nothing applies until you say OK. See and change them in Settings → My outreach inboxes, under \"What the CRM learned from your edits\". They are yours alone: no one else's drafts use them."
_ADMIN = _REP + " You can see or reset any rep's rules there, and switch the whole thing off."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-learning-rules": ["ae", "sdr"], "admin-learning-switch": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "rep_style_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message_type", sa.String(24), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("draft_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("outreach_draft.id", ondelete="CASCADE"), nullable=True),
        sa.Column("original", sa.Text(), nullable=True),
        sa.Column("final", sa.Text(), nullable=True),
        sa.Column("rule_key", sa.String(80), nullable=True),
        sa.Column("text", sa.String(300), nullable=True),
        sa.Column("evidence", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(10), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_rep_style_notes_user_id", "rep_style_notes", ["user_id"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Learning from your edits', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_rep_style_notes_user_id", table_name="rep_style_notes")
    op.drop_table("rep_style_notes")
