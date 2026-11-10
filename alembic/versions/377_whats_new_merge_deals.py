"""What's new: merge two deals into one (10 Nov).

Revision ID: 377
Revises: 376
Create Date: 2026-11-10

No schema change: a What's new row only. Numbers from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "377"
down_revision = "376"
branch_labels = None
depends_on = None

VERSION = "v4.75-merge"
_REP = "When an account has two deals that are really one, the Head of Sales or an admin can now merge them: open the deal that should stay, choose More actions, then Merge another deal into this one. You see what moves first, and nothing is deleted. A merge can be undone for 7 days from the same deal's page."
_NOTES = {"admin": _REP}
_SIMULATIONS = {"admin-merge-deals": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Merge two deals into one', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
