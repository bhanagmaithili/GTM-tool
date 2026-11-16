"""What's new: the Marketing program list starts empty (Reqs, 16 Nov).

Revision ID: 585
Revises: 584
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "585"
down_revision = "584"
branch_labels = None
depends_on = None

VERSION = "v5.38b-mktprog"
_NOTES = {
    "marketing": "The program list starts empty; an admin adds the programs, for example Events and Content, before people can pick one.",
    "admin": "The program list starts empty; add the programs, for example Events and Content, in Settings under Fields & options (Marketing programs) before people can pick one.",
}
_SIMULATIONS = {"marketing-standalone-task": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Task programs', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
