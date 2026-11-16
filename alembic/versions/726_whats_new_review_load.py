"""What's new: the review load on My day.

Revision ID: 726
Revises: 725
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "726"
down_revision = "725"
branch_labels = None
depends_on = None

VERSION = "v5.53-mktrevload"
_NOTES = {
    "admin": "On Marketing My day a Review load card shows, for this week, how many pieces your content sequences will start by channel and how many pieces are waiting for review now, with how many are for you. It shows only when there is something. Nothing is posted or sent.",
    "marketing": "On Marketing My day a Review load card shows, for this week, how many pieces your content sequences will start by channel and how many pieces are waiting for review now, with how many are for you. It shows only when there is something. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-review-load": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review load', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
