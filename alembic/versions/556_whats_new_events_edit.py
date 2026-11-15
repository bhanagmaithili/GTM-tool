"""What's new: edit an event's details and add checklist items (Rakesh, 15 Nov).

Revision ID: 556
Revises: 555
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "556"
down_revision = "555"
branch_labels = None
depends_on = None

VERSION = "v5.34-evedit"
_NOTES = {
    "marketing": "On an event page you can now press Edit details to change its dates, location, city, organiser, owner and expected cost with its currency. Only what you change is saved. The Checklist card has a new Add item button for your own item: what needs doing, the stage, a group, who owns it, when it is due, and whether it is required. Nothing is sent.",
    "admin": "Event pages now have Edit details (dates, location, city, organiser, owner, expected cost and currency) and the Checklist has Add item. They are open to the same people who could already work on events, so no permissions change. Nothing is sent.",
}
_SIMULATIONS = {"events-edit-and-checklist": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Edit event details', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
