"""What's new: Booth capture in the Marketing menu (A19).

Revision ID: 681
Revises: 680
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "681"
down_revision = "680"
branch_labels = None
depends_on = None

VERSION = "v5.60-evboothnav"
_NOTES = {
    "marketing": "Booth capture is now in the Marketing menu, right under Events. It opens the same phone screen the event page offers, where you capture a lead at the booth. A lead rated hot that has no follow-up after two days sends the person who captured it a bell alert, if an admin has switched that alert on. It is off until then, and nothing is emailed or posted.",
}
_SIMULATIONS = {"events-booth-capture-menu": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Booth capture in the menu', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
