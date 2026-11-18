"""What's new: more than one newsletter, each with its own Brevo list and sender (row 18).

Revision ID: 884
Revises: 883
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. Nothing is sent or scheduled; the Brevo slot stays as it is.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "884"
down_revision = "883"
branch_labels = None
depends_on = None

VERSION = "v5.99-newsltrs"
_NOTES = {
    "marketing": "You can now run more than one newsletter. Each newsletter can have its own Brevo list and sender, shown in Publish slots under the Brevo slot. A newsletter with nothing set there uses the Brevo slot's list and sender, as before. A draft goes to Brevo only after final approval, and a person sends it from Brevo.",
    "admin": "Publish slots, under the Brevo slot, has a Newsletters list: give each newsletter its own Brevo list number, sender, reply-to, test addresses and reply mailbox. Leave a box empty to use the slot's value. Make a new newsletter from the Newsletter template in Sequences. Nothing is sent or scheduled, and the Brevo slot stays off until you turn it on.",
}
_SIMULATIONS = {"marketing-newsletters": ["marketing"], "admin-newsletters": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'More than one newsletter', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
