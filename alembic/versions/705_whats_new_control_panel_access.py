"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 705
Revises: 704
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "705"
down_revision = "704"
branch_labels = None
depends_on = None

VERSION = "v5.75-ctrlaccess"
_NOTES = {
    "admin": "Settings, Permissions has a new card, Control panel access. It lists who can open the Control panel in Marketing (the CEO by role, anyone else by a personal grant) and lets an admin give or remove that access, including for admins. Removing it closes the panel for that person at once. Every change goes in the access log.",
    "marketing": "Control panel access is managed in Settings by admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-access": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel access', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
