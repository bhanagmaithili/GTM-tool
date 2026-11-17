"""What's new: an accepted expansion play card shows who got the deal and links to the deal and to Review & send.

Revision ID: 810
Revises: 807
Create Date: 2026-11-17

No schema change: a What's new row only (a NEW row: the 806 hand-over row already ran and is left as shipped). The number is a placeholder until Build
renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "810"
down_revision = "807"
branch_labels = None
depends_on = None

VERSION = "v5.87-explinks"
_NOTES = {
    "marketing": "An accepted expansion play card now shows what accepting made: who the deal went to and when, with a link to the expansion deal and one to Review & send, where the draft email waits unsent.",
    "admin": "Expansion plays: an accepted card now shows who got the expansion deal and when, with links to the deal and to Review & send. Read-only; nothing is sent.",
}
_SIMULATIONS = {"marketing-expansion-links": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Expansion cards show what accepting made', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
