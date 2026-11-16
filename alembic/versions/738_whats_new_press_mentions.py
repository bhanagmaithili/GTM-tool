"""What's new: Mentions this month on the Press targets page.

Revision ID: 738
Revises: 737
Create Date: 2026-11-17

No schema change: a What's new row only (the table is 805). The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "738"
down_revision = "737"
branch_labels = None
depends_on = None

VERSION = "v5.52-mktmentions"
_NOTES = {
    "marketing": "On Press targets there is a new card, Enter this month's mentions: type the number of analyst and press mentions for a month, an optional note, and up to 10 outlet and link rows. A number a sync already filled is never replaced. A listed mention can be linked to a target, and shows in that target's history. Nothing is sent.",
    "admin": "Press targets has a new card, Enter this month's mentions: analyst and press mention counts per month (marked manual, changes logged with who) and up to 10 outlet and link rows, optionally linked to a press target. Future months are refused. Nothing is sent.",
}
_SIMULATIONS = {"marketing-press-mentions": ["marketing"], "admin-press-mentions": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Press mentions', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
