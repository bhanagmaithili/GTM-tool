"""What's new: Brevo's lists and senders show on the Brevo card in Settings (18 Nov).

Revision ID: 881
Revises: 880
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "881"
down_revision = "880"
branch_labels = None
depends_on = None

VERSION = "v5.99-brevolists"
_NOTES = {
    "admin": "Settings > Integrations > Brevo has a new button, Show lists and senders. It reads Brevo with the saved key and shows each contact list (id, name, size) and each configured sender (name, email, active or not). It only reads: nothing is changed or sent in Brevo, the key is never shown, and nothing is read until you press the button.",
}
_SIMULATIONS = {"admin-brevo-lists": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Brevo lists and senders', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
