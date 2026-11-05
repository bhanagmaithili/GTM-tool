"""What's new: Send all back to review, for LinkedIn steps waiting for Watchtower (5 Nov).

Revision ID: 333
Revises: 332
Create Date: 2026-11-05

No schema change: a What's new row only. The down_revision is the head this branch was built on; Deploy re-points it behind 332 (this branch is built on the catch-up migration, 331).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "333"
down_revision = "332"
branch_labels = None
depends_on = None

VERSION = "v4.48-send-back"
_REP = (
    "Review & send > Waiting for Watchtower has Send all back to review. It puts your LinkedIn steps that were waiting for Watchtower back as drafts with their "
    "words kept, so you can use Open link and send them yourself. Nothing is sent or logged, and approving a step again undoes it."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-send-back": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Send all back to review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
