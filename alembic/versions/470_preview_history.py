"""Previews written in a sequence's Preview are kept for the rep to come back to (14 Nov).

Revision ID: 470
Revises: 469
Create Date: 2026-11-14

Rakesh, 14 Nov: the real-preview panel must keep the recent previews it generated (per rep, per step, for a while), so coming back later shows
them instead of blanking and forcing a re-run. They went blank because saving a draft gives its steps new ids. One new empty column on the
preview table (the step's place in the sequence) and a What's new row. No existing row is rewritten.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "470"
down_revision = "469"
branch_labels = None
depends_on = None

VERSION = "v5.14-prev-kept"
_REP = (
    "Previews you have written for a real prospect in a sequence's Preview are now kept for 14 days. Opening Preview again shows the last prospect you "
    "tried, with what was written, and Recent previews lets you switch to the others. They stay after you save changes to the sequence; one written "
    "before the step was last saved says so, and Write again refreshes it. The line naming the example person and time zone at the top is gone."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-preview-kept": ["ae", "sdr", "partner"], "admin-preview-kept": ["admin"]}


def upgrade() -> None:
    op.add_column("outreach_draft_preview", sa.Column("step_number", sa.Integer(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Previews are kept for you to come back to", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("outreach_draft_preview", "step_number")
