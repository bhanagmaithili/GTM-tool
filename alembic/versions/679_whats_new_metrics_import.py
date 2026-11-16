"""What's new: the Control panel can import outside-tool numbers from a CSV (16 Nov).

Revision ID: 679
Revises: 678
Create Date: 2026-11-16

No schema change: a What's new row only. Provisional number; Build renumbers it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "679"
down_revision = "678"
branch_labels = None
depends_on = None

VERSION = "v5.63-metricimport"
_NOTES = {
    "admin": "On the Control panel, Edit tiles and numbers now has Import numbers from a CSV. The file has source, key, value and as_of (a date), and optionally unit, motion and note. Check file lists every row that would be stored, the ones already stored and the ones that cannot be read; nothing is stored until you press Store, and the same file twice adds nothing. Nothing is sent."
}
_SIMULATIONS = {"admin-metrics-import": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Import numbers into the Control panel', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
