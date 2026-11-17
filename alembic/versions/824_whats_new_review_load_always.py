"""What's new: the Review load card always shows, with a plain line for an empty week or a failed load (X-11).

Revision ID: 824
Revises: 823
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "824"
down_revision = "823"
branch_labels = None
depends_on = None

VERSION = "v5.9x-rl-always"
_NOTE = "The Review load card on Marketing My day now always shows. In a week with nothing to review it says 'Nothing expected or waiting this week.', and if it cannot load it says 'Review load could not be loaded.' instead of vanishing. Use the arrows to look at the week before or after. It only counts; nothing is sent or posted."
_NOTES = {"admin": _NOTE, "marketing": _NOTE}
_SIMULATIONS = {"marketing-review-load-always": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review load', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
