"""What's new: Engage on LinkedIn only warns "the post is a competitor's" for a watched competitor's post (5 Nov).

Revision ID: 313
Revises: 310
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "313"
down_revision = "310"
branch_labels = None
depends_on = None

VERSION = "v4.45-engage-line"
_REP = "On My day's Engage on LinkedIn, \"The post is a competitor's, so don't engage on it\" now shows only on a post by a competitor on the watch list. Your prospects' own posts and new roles no longer carry it."
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-engage-competitor-line": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Engage on LinkedIn: the competitor warning', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
