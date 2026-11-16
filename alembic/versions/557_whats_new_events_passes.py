"""What's new: Marketing sets the passes included in an event package (Rakesh, 15 Nov).

Revision ID: 557
Revises: 556
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "557"
down_revision = "556"
branch_labels = None
depends_on = None

VERSION = "v5.34-evpasses"
_NOTES = {
    "marketing": "On the Accounts tab of an event, the Passes section now has a box, Passes included in the package. Type the number and press Save. Reps can then nominate people up to that number. Order is also a new kind of document you can attach to an event; it never counts as the signed agreement. Nothing is sent.",
    "admin": "Marketing and marketing heads can now set the passes included in an event package, as well as you. Order is a new document kind on an event and does not count as the agreement. No other permission changes. Nothing is sent.",
}
_SIMULATIONS = {"events-passes-box": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Passes in the package', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
