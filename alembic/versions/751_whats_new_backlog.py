"""What's new: the Marketing backlog.

Revision ID: 751
Revises: 750
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "751"
down_revision = "750"
branch_labels = None
depends_on = None

VERSION = "v5.52-mktbacklog"
_NOTES = {
    "marketing": "Backlog, in the Marketing menu under Sequences, keeps a list of ideas for each channel. The channel's owner, a Marketing head or an admin accepts, edits or rejects them (a rejection needs a reason, so the same idea isn't suggested again), and an idea you add yourself starts Accepted. Everyone in Marketing can read it. Nothing is sent.",
}
_SIMULATIONS = {"marketing-backlog": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Backlog', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
