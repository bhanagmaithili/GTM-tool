"""What's new: a held step on a prospect's Outreach tab shows why, with no Skip (5 Nov).

Revision ID: 305
Revises: 302
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "305"
down_revision = "302"
branch_labels = None
depends_on = None

VERSION = "v4.42-held-skip"
_REP = "On a prospect's Outreach tab, a step that's held (Not a fit, finance title, deleted account) shows why instead of a Skip button."
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-held-no-skip": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Held steps show why, with no Skip', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
