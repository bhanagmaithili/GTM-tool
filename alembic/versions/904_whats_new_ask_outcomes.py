"""What's new: review ask outcomes by month and by client, with a CSV (D40-4).

Revision ID: 904
Revises: 834
Create Date: 2026-11-18

No schema change: a What's new row only. The number and the parent are placeholders until Build renumbers and chains it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "904"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.86-askresults"
_NOTES = {
    "marketing": "Advocacy asks has an Outcomes table under the Review asks audit: for each of the last six months, how many review asks went out, how many were answered, agreed, published (marked done), declined, got no response or are still open. Below it, the same counts for each client. Download CSV gives one row per client per month for the sheet. It only reads the ask log; nothing is sent or changed.",
    "admin": "The same Outcomes table and CSV are on Advocacy asks. The CSV download goes in the export log first, like the other exports.",
}
_SIMULATIONS = {"marketing-ask-outcomes": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ask outcomes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
