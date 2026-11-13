"""What's new: a Designation filter on Prospects, Accounts, Sequences and a campaign's People tab (14 Nov).

Revision ID: 470
Revises: 464
Create Date: 2026-11-14

No schema change: a What's new row only. 464 is the main head at the time; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "470"
down_revision = "464"
branch_labels = None
depends_on = None

VERSION = "v5.10-title-pick"
_NOTE = "Prospects, Accounts, Sequences and a campaign's People tab have a Designation filter. Type a job title such as vice president to list the matching titles with how many people have each (VP and SVP count as vice president), tick the ones you want, or use Select all to keep the words as one rule. On Accounts it narrows the list to accounts that have such a person; on Sequences, to the sequences that have at least one person with that designation in them."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-designation-filter": ["ae", "sdr", "partner"], "admin-designation-filter": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Filter people by designation', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
