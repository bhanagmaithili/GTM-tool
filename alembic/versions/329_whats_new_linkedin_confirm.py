"""What's new: LinkedIn steps say Waiting for LinkedIn from the click and Confirmed the moment Watchtower sees them sent (5 Nov).

Revision ID: 329
Revises: 328
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "329"
down_revision = "328"
branch_labels = None
depends_on = None

VERSION = "v4.49-confirm"
_REP = (
    "LinkedIn steps: Open link copies the message and opens the conversation (or their profile), and the card says Waiting for LinkedIn. Paste and send it there: "
    "Watchtower confirms it within seconds, the card shows Confirmed with the time, and the step leaves your queue. No refresh, and no Mark sent unless Watchtower isn't running."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-linkedin-confirm": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn: waiting and confirmed', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
