"""What's new: the writing rules also mark deal-cycle emails (6 Nov).

Revision ID: 360
Revises: 359
Create Date: 2026-11-06

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "360"
down_revision = "359"
branch_labels = None
depends_on = None

VERSION = "v4.65-deal-wr"
_NOTE = "The writing rules that mark prospect drafts now also mark the emails the agent writes on a deal (intro, notes, follow-ups): buzzwords, em dashes, stock lines, \"not just X, but Y\" and lists of three show as a flag on the card. There is no word limit on these. A flag never stops you sending, and words you edit are yours."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-deal-writing-flags": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Writing rules on deal emails', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
