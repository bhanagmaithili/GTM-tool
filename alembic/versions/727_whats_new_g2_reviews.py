"""What's new: G2 reviews.

Revision ID: 727
Revises: 726
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "727"
down_revision = "726"
branch_labels = None
depends_on = None

VERSION = "v5.69-g2reviews"
_NOTES = {
    "admin": "Settings > Integrations has a G2 card: paste the G2 vendor API token and the product id (the token is never shown again), press Test connection and Dry run, then turn it on, and the CRM reads your review count, rating and new reviews every Tuesday with no typing. It ships OFF and only reads from G2. A number someone typed is never overwritten.",
}
_SIMULATIONS = {"admin-g2-reviews": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'G2 reviews', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
