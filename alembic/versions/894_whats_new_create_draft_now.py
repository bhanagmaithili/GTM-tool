"""What's new: a piece approved before its tool was switched on gets a Create the draft now button.

Revision ID: 894
Revises: 893
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. Nothing is sent or posted.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "894"
down_revision = "893"
branch_labels = None
depends_on = None

VERSION = "v5.99-startnow"
_NOTES = {
    "marketing": "A piece that was approved before its tool (Brevo, Gmail, the website, YouTube) was switched on now has a button on its card: Create the draft now. It asks first, then starts the piece in the tool the same way approval would have. Nothing is sent or posted.",
    "admin": "Same button for you on any approved piece the tool never started. If a setting is missing (the Brevo list, say), the card says so in plain words and Try again takes it from there.",
}
_SIMULATIONS = {"marketing-create-draft-now": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Start an approved piece now', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
