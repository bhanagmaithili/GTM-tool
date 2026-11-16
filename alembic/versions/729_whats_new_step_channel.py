"""What's new: a sequence step shows the channel it uses by name.

Revision ID: 729
Revises: 728
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "729"
down_revision = "728"
branch_labels = None
depends_on = None

VERSION = "v5.52-mktstepch"
_NOTES = {
    "marketing": "A sequence step now shows the channel it uses by name. A step with no channel of its own reads, for example, Pillar pages (5) - from sequence; if the sequence has no channel it says No channel set. Nothing is sent.",
}
_SIMULATIONS = {"marketing-step-channel": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Step channel', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
