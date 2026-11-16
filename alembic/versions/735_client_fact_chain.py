"""Approved facts: the approval steps a fact is on (a new fact can go through three, a change through two).

Revision ID: 735
Revises: 734
Create Date: 2026-11-17

Two columns (steps and the current step) and the What's new row 'Fact approvals' (idempotent). Placeholder number ("renumber by Build"). Stacked on facts v5 and the Brief stack; the X-6 migrations 732 to 734
hang off 726 as placeholders, so Build renumbers all of these in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "735"
down_revision = "734"
branch_labels = None
depends_on = None

VERSION = "v5.55-mktfactchain"
_NOTES = {"marketing": "A new approved fact can now go through three approval steps and a change to an approved fact through two. Set the steps in Approval settings (New approved fact, Change to an approved fact) or fill them in with Suggested chains. A fact shows its step beside who approves it. With no steps a fact has one approver, as before. Nothing is sent."}
_SIMULATIONS = {"marketing-fact-approvals": ["marketing"]}


def upgrade() -> None:
    op.add_column("client_facts", sa.Column("chain", postgresql.JSONB(), nullable=True))
    op.add_column("client_facts", sa.Column("chain_step", sa.Integer(), server_default="0", nullable=False))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Fact approvals', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("client_facts", "chain_step")
    op.drop_column("client_facts", "chain")
