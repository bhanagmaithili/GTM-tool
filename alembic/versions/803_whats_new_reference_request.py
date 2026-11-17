"""What's new: a customer's owner gets a bell when someone asks to use that customer as a reference (D41).

Revision ID: 803
Revises: 802
Create Date: 2026-11-17

No schema change: a What's new row only. Placeholder number: Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "803"
down_revision = "802"
branch_labels = None
depends_on = None

VERSION = "v5.57-refrequest"
_NOTES = {
    "ae": "Reference requests: when a colleague wants to name one of your customers as a reference for a prospect, you get a bell, and it opens the Reference requests page. There you see who asked and why, then approve or decline, and the page keeps the history of the ones you answered. Nothing reaches the customer until you approve, and an approved request counts as one use and starts the 90-day cool-down for that customer.",
    "sdr": "Reference requests: when a colleague wants to name one of your customers as a reference for a prospect, you get a bell, and it opens the Reference requests page. There you see who asked and why, then approve or decline, and the page keeps the history of the ones you answered. Nothing reaches the customer until you approve, and an approved request counts as one use and starts the 90-day cool-down for that customer.",
}
_SIMULATIONS = {"rep-reference-request": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Reference requests', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
