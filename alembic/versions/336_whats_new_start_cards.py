"""What's new: Campaigns to start shows only accounts with someone to start, ignores Instantly, and links names to Activity (5 Nov).

Revision ID: 336
Revises: 335
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "336"
down_revision = "335"
branch_labels = None
depends_on = None

VERSION = "v4.52-start-card"
_REP = (
    "Campaigns to start now shows only accounts with someone you can start, anyone left over from Instantly can be started, a card closes once everyone on it is in a campaign, "
    "and a name that can't start (replied, already in a campaign) links to their Activity tab."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-start-cards": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Campaigns to start, tidied', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
