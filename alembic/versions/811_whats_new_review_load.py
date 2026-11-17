"""What's new: the review load on My day.

Revision ID: 811
Revises: 810
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "811"
down_revision = "810"
branch_labels = None
depends_on = None

VERSION = "v5.53-mktrevload"
_NOTES = {
    "admin": "My day now has a Review load card: for each channel, how many pieces are due for review this week (from the channel's Target output, or the sequence's own rhythm), how many are already in review and how many wait for you. Use the arrows for the week before or after. Each channel opens its sequences. The card is always there: in a quiet week it says nothing is expected or waiting. It is a read-only count: nothing is sent or posted.",
    "marketing": "My day now has a Review load card: for each channel, how many pieces are due for review this week (from the channel's Target output, or the sequence's own rhythm), how many are already in review and how many wait for you. Use the arrows for the week before or after. Each channel opens its sequences. The card is always there: in a quiet week it says nothing is expected or waiting. It is a read-only count: nothing is sent or posted.",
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
