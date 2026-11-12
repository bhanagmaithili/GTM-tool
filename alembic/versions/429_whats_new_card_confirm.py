"""What's new: a LinkedIn card says Waiting for Watchtower to confirm until it is recorded (12 Nov).

Revision ID: 429
Revises: 428
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "429"
down_revision = "428"
branch_labels = None
depends_on = None

VERSION = "v4.91-cardwait"
_REP = 'After you press Open link or Approve and open link, the card says Waiting for Watchtower to confirm. When Watchtower records that you sent it, the card shows it done and leaves your list. It stays on Review & send, with those words, for as long as Watchtower has not confirmed it. If you come back and it is still there after you sent it, tell us: that is a sync problem. You can also press Mark sent.'
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-linkedin-card-confirm": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn cards wait for Watchtower to confirm', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
