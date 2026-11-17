"""What's new: a sequence's owner can be changed from its drawer, and the steps' save keeps what was typed above them.

Revision ID: 818
Revises: 817
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "818"
down_revision = "817"
branch_labels = None
depends_on = None

VERSION = "v5.60-mktseqown"
_NOTES = {
    "marketing": "A content sequence's drawer now has an Owner box: pick who owns it and press Save owner (changing an approved sequence asks for approval again). Pressing Save steps now also saves the audience, motion or theme request you typed above the steps; before, those had their own Save buttons and were lost if you only saved the steps.",
}
_SIMULATIONS = {"marketing-sequence-owner": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sequence owner', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
