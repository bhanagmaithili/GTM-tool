"""What's new: Event fit summary panel (A26).

Revision ID: 691
Revises: 690
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "691"
down_revision = "690"
branch_labels = None
depends_on = None

VERSION = "v5.61-evfitpanel"
_NOTES = {
    "marketing": "The Fit summary on an event page is now a proper panel: how many accounts match our profile, how many have the right person going, accounts by fit grade and by motion, the recommendation, and the five best accounts by name (Show all lists the rest). While the score runs in parts it says which part, for example 3 of 6. Before the first run it says what the score does. Nothing changes on any account or owner.",
    "admin": "The Fit summary on an event page is now a proper panel with counts by fit grade and motion, the recommendation and the top accounts. The Run fit score button reads Re-run once scored, and says Agent not set up beside it while the events.fit_score slot is off in Settings. Running it spends Studio tokens, so it stays a button press.",
}
_SIMULATIONS = {"events-fit-summary-panel": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event fit summary panel', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
