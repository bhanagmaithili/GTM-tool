"""What's new: LinkedIn Open link, then Mark sent; a check unanswered in 48 hours counts as sent (Rakesh, 5 Nov).

Revision ID: 293
Revises: 292
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "293"
down_revision = "292"
branch_labels = None
depends_on = None

VERSION = "v4.38-open-link"
_REP = (
    "LinkedIn: Send manually is now Open link. It copies the message and opens their profile, and the card stays where it is. Once "
    "it's gone, press Mark sent. If Watchtower doesn't check it within 48 hours, it counts as sent and the campaign moves on."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-linkedin-send-by-hand": ["ae", "sdr"], "rep-linkedin-mark-sent-checked": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Open link, then Mark sent', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
