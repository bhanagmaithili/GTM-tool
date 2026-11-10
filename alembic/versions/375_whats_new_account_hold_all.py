"""What's new: Pause account holds the account for every rep (10 Nov).

Revision ID: 371
Revises: 374
Create Date: 2026-11-10

No schema change: a What's new row only. Number and down_revision from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "375"
down_revision = "374"
branch_labels = None
depends_on = None

VERSION = "v4.74-hold-all"
_REP = "Pause account now holds the account for every rep, not just you. Pausing it stops every campaign you may pause there, and holds the account so nobody (you, the SDR or the AE) can start a campaign there, and no drafts are written, until you resume it or its resume date comes. A rep blocked by your hold is told it is on hold and who resumes it. Annie reviews it with the pause."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _REP}
_SIMULATIONS = {"rep-hold-all": ["ae", "sdr"], "admin-hold-all": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pause account holds it for every rep', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
