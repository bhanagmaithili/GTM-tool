"""Writing rules: a log of what agents' words broke, and its What's new (6 Nov).

Revision ID: 353
Revises: 352
Create Date: 2026-11-06

Adds writing_check_log (one row per rule an agent's draft broke, by message type) and a What's new row.
The rules themselves live in the workspace settings, so nothing else changes. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "353"
down_revision = "352"
branch_labels = None
depends_on = None

VERSION = "v4.60-writing"
_REP = "Drafts are now checked against Beacon's writing rules: no stock openers or closers, no buzzwords, no em dashes, no \"not just X, but Y\", no lists of three, and a word limit for each kind of message. When a draft breaks one you'll see it marked on the card. It never stops you sending, and anything you edit is yours."
_ADMIN = _REP + " Settings → Writing rules is where the banned list and the word limits are edited, where you can see how often each rule is being broken, and where you can switch on a one-time rewrite (off to start with, as it uses agent credits)."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-writing-rules": ["ae", "sdr"], "admin-writing-rules": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "writing_check_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("draft_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message_type", sa.String(24), nullable=False),
        sa.Column("rule", sa.String(24), nullable=False),
        sa.Column("retried", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_writing_check_log_created_at", "writing_check_log", ["created_at"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Writing rules', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_writing_check_log_created_at", table_name="writing_check_log")
    op.drop_table("writing_check_log")
