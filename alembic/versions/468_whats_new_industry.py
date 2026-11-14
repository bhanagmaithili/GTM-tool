"""What's new: an Industry filter on Accounts (14 Nov).

Revision ID: 468
Revises: 467
Create Date: 2026-11-14

No schema change: a What's new row only. 467 is the train head at the time; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "468"
down_revision = "467"
branch_labels = None
depends_on = None

VERSION = "v5.12-industry"
_NOTE = "Accounts has an Industry filter. Type a word such as software to list the matching industries with how many accounts have each, tick the ones you want, or use Select all to keep the words as one rule. Accounts with no industry are their own choice. Nothing else changes."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-accounts-industry": ["ae", "sdr", "partner"], "admin-accounts-industry": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Filter accounts by industry', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
