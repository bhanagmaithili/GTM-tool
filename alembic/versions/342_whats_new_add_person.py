"""What's new: Add a person on an account's People tab (6 Nov).

Revision ID: 342
Revises: 341
Create Date: 2026-11-06

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "342"
down_revision = "341"
branch_labels = None
depends_on = None

VERSION = "v4.55-add-person"
_NOTE = (
    "An account's People tab now has Add a person. It opens the usual Add a prospect form with the account already chosen. Someone whose email is already a prospect is "
    "refused, so nobody is added twice, and the new person takes the account's AE and SDR. Partner accounts don't have it."
)
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-add-person-ae": ["ae"], "rep-add-person-sdr": ["sdr"], "admin-add-person": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add a person on an account', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
