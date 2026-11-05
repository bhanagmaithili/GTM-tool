"""What's new: the Ignored tab names every reason, so its counts add up, and accounts routed to Partnerships are reviewed there (6 Nov).

Revision ID: 309
Revises: 308
Create Date: 2026-11-06

No schema change: a What's new row only. The view is sourcing/ignored.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "309"
down_revision = "308"
branch_labels = None
depends_on = None

VERSION = "v4.43-ignreasons"
_NOTE = (
    "The Ignored tab now shows two more reasons, Agency, low fit and Routed to Partnerships, so the reason counts add up to the total; "
    "accounts routed to Partnerships say In Partner sourcing instead of Un-ignore, as they're reviewed there."
)
_NOTES = {"annie": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"annie-ignored-view": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Every ignored reason counted', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
