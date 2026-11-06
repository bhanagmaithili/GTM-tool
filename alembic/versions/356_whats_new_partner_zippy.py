"""What's new: Zippy follows the workspace (6 Nov).

Revision ID: 356
Revises: 355
Create Date: 2026-11-06

No schema change: a What's new row only. Partnerships batch 5 (A3). Provisional number: Deploy re-points it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "356"
down_revision = "355"
branch_labels = None
depends_on = None

VERSION = "v4.61-p-zippy"
_PARTNER = (
    "Zippy now answers in the workspace you are in. In Partnerships it finds Partnerships meetings only, knows the team target ($1.18M new ARR from 32 deals) "
    "and how far the team is, and says plainly that Partnerships has no library of its own yet rather than offering Sales collateral."
)
_NOTES = {"partner": _PARTNER, "admin": _PARTNER}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Zippy follows the workspace', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps([]), "personas": json.dumps({})},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
