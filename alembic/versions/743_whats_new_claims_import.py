"""What's new: import competitor claims from a CSV.

Revision ID: 743
Revises: 742
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "743"
down_revision = "742"
branch_labels = None
depends_on = None

VERSION = "v5.81-mktclaimcsv"
_NOTES = {
    "marketing": "On Competitor claims, Import a CSV adds a whole list of claims: ID, competitor, claim, source URL, date seen and expires. The file is checked first and shows what it would add, leave alone or refuse; claims are added as drafts for the product reviewer or an admin to approve, and a claim that already exists is never changed. Nothing is sent.",
}
_SIMULATIONS = {"marketing-claims-import": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Claims CSV', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
