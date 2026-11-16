"""What's new: the seven agent buttons on an event, and Not needed on a checklist row (Events E7, 16 Nov).

Revision ID: 624
Revises: 615
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the migrations before it
on its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "624"
down_revision = "623"
branch_labels = None
depends_on = None

VERSION = "v5.58-evslotbtns"
_NOTE = (
    "An event now has a button for each of its seven agents, and each stays off with 'Agent not set up' beside it until an admin has set that agent up. "
    "Fit summary (Overview): Run fit score. A big event is scored 50 companies at a time and the parts merge into the one summary. "
    "Accounts: Rank companies not going, and Suggest who gets a pass. Checklist: Tailor with agent. Goodies (Logistics): Suggest quantities. "
    "Brief packs (Overview): Make brief pack for a traveller. Debrief (At the event): Run debrief with the day's notes. "
    "Every answer only shows or is stored as a draft or a suggestion: nothing is added, changed or sent until a person decides, and no owner changes. "
    "The checklist agent's extra items wait under the checklist for you to add. "
    "Checklist rows still cannot be deleted. If a row you added is not needed for an event, press Not needed on it: it counts as done, its task closes, and you can reopen it from the status list."
)
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-slot-buttons": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Agent buttons and Not needed on events', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
