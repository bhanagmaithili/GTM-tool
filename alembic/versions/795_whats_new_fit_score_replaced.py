"""What's new: the earlier fit score is gone from the Fit summary, replaced by Run fit check (17 Nov).

Revision ID: 795
Revises: 794
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "795"
down_revision = "794"
branch_labels = None
depends_on = None

VERSION = "v5.82-evfitmoved"
_NOTE = "The earlier fit score is gone from the Fit summary: the Run fit check summary replaces it. The old block rated only the companies the sweep happened to find, so it could show a skip that the new summary does not stand behind. Everything now lives in the one summary on the event's Overview, under Fit summary: the verdict with its reason, the gates, the evidence and the researched companies. To get a summary, press Run fit check (Re-run once there is one). Nothing was lost or rolled back, and nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-fit-score-replaced": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: the earlier fit score is replaced', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
