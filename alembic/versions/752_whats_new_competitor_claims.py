"""What's new: the competitor claims library and its link to comparison pages.

Revision ID: 752
Revises: 751
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "752"
down_revision = "751"
branch_labels = None
depends_on = None

VERSION = "v5.80-mktclaims"
_NOTES = {
    "marketing": "Under Customers there is a new page, Competitor claims: what we may say about a competitor, with its source and an end date (six months after it was seen unless you set one). The product reviewer or an admin approves a claim, and changing its wording sends it back for approval. On a comparison page in Review & send you can pick the approved claims it uses, and the page can't be approved while one of them is waiting or expired. Nothing is sent.",
}
_SIMULATIONS = {"marketing-competitor-claims": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Rival claims', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
