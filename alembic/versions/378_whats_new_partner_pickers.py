"""What's new: account fields on a Partnerships page offer Partnerships' accounts (10 Nov).

Revision ID: 378
Revises: 377
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "378"
down_revision = "377"
branch_labels = None
depends_on = None

VERSION = "v4.78-pickers"
_NOTE = "On a Partnerships page, every account field (a new deal, a task, a prospect) now searches the accounts Partnerships works, not the Sales list. The new-deal dialog starts from the partner's own AE and SDR. Sales pages work as before."
_NOTES = {"partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"partner-pickers": ["partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner account pickers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
