"""What's new: an admin adds a newsletter in one form (row 18).

Revision ID: 885
Revises: 884
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. Nothing is sent or scheduled; the Brevo slot stays as it is.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "885"
down_revision = "884"
branch_labels = None
depends_on = None

VERSION = "v5.99-newsadd"
_NOTES = {
    "admin": "Publish slots, under the Brevo slot, has an Add newsletter button. One form makes the newsletter: its name, how often it goes out, who owns and approves it, and its own Brevo list and sender. It is made as a draft sequence from the Newsletter template, for you to send for approval as usual. Nothing is sent or scheduled, and the Brevo slot stays off until you turn it on.",
}
_SIMULATIONS = {"admin-newsletter-add": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add a newsletter', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
