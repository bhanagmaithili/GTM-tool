"""What's new: Add to a sequence is off for finance titles and deleted accounts, and who's left out shows first (5 Nov).

Revision ID: 307
Revises: 300
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "307"
down_revision = "300"
branch_labels = None
depends_on = None

VERSION = "v4.43-left-out"
_REP = (
    "Add to a sequence is greyed out for a finance title or someone on a deleted account (hover to see why), and the add window lists who's "
    "left out before you pick a sequence. On a prospect's Outreach tab, each step shows one state: a cancelled one says so, and \"Going now\" only after Send now."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-add-left-out": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Who can''t be added, before you pick', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
