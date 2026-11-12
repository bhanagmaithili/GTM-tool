"""What's new: every person's name in Review & send is a link to their page (13 Nov).

Revision ID: 447
Revises: 446
Create Date: 2026-11-13

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "447"
down_revision = "446"
branch_labels = None
depends_on = None

VERSION = "v4.97-namelink"
_REP = "In Review & send, every person's name is now a link to their page, on every card and row: Needs you, Due today, Overdue, Approved, Watchtower, Sent today, campaign starts and finished campaigns. Click the name to read more about them, check their LinkedIn or decide; use ctrl or cmd click to open it in a new tab. Clicking anywhere else on the row opens it as before, and clicking the name does not also open the row."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-name-link": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Every name in Review & send is a link to the person', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
