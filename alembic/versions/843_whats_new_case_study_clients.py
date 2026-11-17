"""What's new: the theme task of a Case studies sequence lists the customers a case study may be about (only those whose case-study permission is in force).

Revision ID: 843
Revises: 842
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. Read only: nothing is sent or posted.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "843"
down_revision = "842"
branch_labels = None
depends_on = None

VERSION = "v5.63-csclients"
_NOTES = {
    "marketing": "The Give the theme task of a Case studies sequence now lists the customers you may write a case study about: only those whose case-study permission is in force (granted, not expired, with the sign-off on record). With none, it says so. The case-study chain is unchanged: writer, account owner, the client step, then the head. Nothing is sent or posted.",
}
_SIMULATIONS = {"marketing-case-study-clients": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Case study clients', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
