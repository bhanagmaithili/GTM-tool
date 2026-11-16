"""What's new: a Proposed event fills its own date and website and scores its fit by itself (17 Nov).

Revision ID: 760
Revises: 721
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "760"
down_revision = "721"
branch_labels = None
depends_on = None

VERSION = "v5.73-evproposed"
_NOTE = "A Proposed event now picks up what the sweep finds. If its date or website is blank, the sweep fills it in (a value someone typed is never replaced), and the weekly sweep now also looks at Proposed events that have no date or no website. Once the sweep has found who is taking part, the fit score on the Overview starts by itself, once, so the shortlist is ready to read. It runs only while the fit-score agent is switched on in Settings; while it is off nothing starts and nothing is spent. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-proposed-auto": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Proposed events fill themselves in', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
