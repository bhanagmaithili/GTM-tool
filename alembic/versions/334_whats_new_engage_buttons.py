"""What's new: Engage on LinkedIn cards have Open link and Open profile (5 Nov).

Revision ID: 334
Revises: 333
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "334"
down_revision = "333"
branch_labels = None
depends_on = None

VERSION = "v4.51-engage-btn"
_REP = "On My day's Engage on LinkedIn cards, Open link goes to the post (or the Sales Navigator page), and Open profile goes to the person's own LinkedIn page, so you can message them without Sales Navigator."
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-engage-buttons": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Engage: Open link and Open profile', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
