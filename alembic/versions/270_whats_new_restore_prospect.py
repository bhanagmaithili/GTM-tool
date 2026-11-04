"""What's new for Restore on a rejected prospect (admins; Rakesh's 3 Nov verdict).

Revision ID: 270
Revises: 265
Create Date: 2026-11-04

No schema change: a What's new row only. Restore writes nothing new: the prospect's own columns and a timeline note.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "270"
down_revision = "265"
branch_labels = None
depends_on = None

VERSION = "v4.28-restore"
_NOTES = {
    "admin": (
        "A rejected prospect can come back: open them and press Restore next to \"Someone turned them down\" (or use it in a rejected "
        "row's Review column). They go back to Waiting for review for whoever decides them by the usual rule, their rejection reason "
        "and suppression are cleared, and their timeline keeps a note of who restored them and what the rejection said. Someone whose "
        "account is Not a fit comes back by undoing Not a fit, and Do not contact stays out."
    ),
}
_SIMULATIONS = {"admin-restore-prospect": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Restore a rejected prospect', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
