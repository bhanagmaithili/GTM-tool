"""What's new: LinkedIn steps sent by hand are matched from what Watchtower has read (12 Nov).

Revision ID: 420
Revises: 419
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "420"
down_revision = "419"
branch_labels = None
depends_on = None

VERSION = "v4.88-lireads"
_REP = "A LinkedIn connect step you sent by hand is now marked sent when Watchtower's reads of your Sent invitations or Connections show an invitation sent, or a connection made, on or after the day the step was made. If you had already invited or connected with them before the step was made, the step says so and you decide. Conversations that show only a member id are matched to the one person with an open message step of that exact name once you have sent something."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-linkedin-reads-matched": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn steps sent by hand are matched from Watchtower reads', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
