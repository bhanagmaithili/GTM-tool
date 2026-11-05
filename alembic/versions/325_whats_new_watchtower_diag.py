"""What's new: LinkedIn sending shows each rep's last Watchtower events and version (5 Nov).

Revision ID: 325
Revises: 324
Create Date: 2026-11-05

No schema change: a What's new row only. For admins and the people who run LinkedIn sending; reps don't see it, so no simulation.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "325"
down_revision = "324"
branch_labels = None
depends_on = None

VERSION = "v4.46-wt-diag"
_ADMIN = "Settings > Agents & Workflows > LinkedIn sending shows each rep's last Watchtower events and version, so a pause can be explained."
_NOTES = {"admin": _ADMIN, "annie": _ADMIN}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'What Watchtower saw', CAST(:notes AS jsonb), CAST('[]' AS jsonb), CAST('{}' AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
