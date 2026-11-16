"""What's new: Marketing content sequences (S1).

Revision ID: 631
Revises: 630
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "631"
down_revision = "630"
branch_labels = None
depends_on = None

VERSION = "v5.43-mktseq"
_NOTES = {
    "marketing": "New: Sequences, in the Marketing menu. A sequence is a repeating content job, like a weekly post: its steps (give the theme, draft, review, approve, publish), who does each and when. Once its approver approves it, each period gets its own tasks and a draft piece in Review & send. Nothing is posted or sent by the CRM.",
    "admin": "Sequences has a switch for the daily runner, off until you turn it on. While it is off, approved sequences make no tasks or pieces. Changing an approved sequence sends it back for approval.",
}
_SIMULATIONS = {"marketing-sequences": ["marketing"], "admin-sequences-runner": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sequences', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
