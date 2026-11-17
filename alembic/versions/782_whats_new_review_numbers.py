"""What's new: Marketing types the monthly review-site numbers (Capterra, Gartner, G2).

Revision ID: 782
Revises: 781
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "782"
down_revision = "781"
branch_labels = None
depends_on = None

VERSION = "v5.50-mktrevnums"
_NOTES = {
    "marketing": "The Marketing page has a new card, Enter this month's numbers: type each review site's (G2, Capterra, Gartner) review count, average rating and new reviews for a month. A synced number is never replaced, and you get a task on the 1st. Nothing is sent.",
    "admin": "The Marketing page has a new card, Enter this month's numbers, for the monthly G2, Capterra and Gartner review numbers. Typed numbers are marked manual and changes are logged with who. The Review sites owner gets a task on the 1st. Nothing is sent.",
}
_SIMULATIONS = {"marketing-review-numbers": ["marketing"], "admin-review-numbers": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review numbers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
