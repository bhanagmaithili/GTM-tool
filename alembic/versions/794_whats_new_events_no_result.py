"""What's new: an empty fit check reads as No usable result, and the fit slot must be type Workflow (17 Nov).

Revision ID: 794
Revises: 793
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "794"
down_revision = "793"
branch_labels = None
depends_on = None

VERSION = "v5.81-evnoresult"
_NOTE = "If the event fit check comes back empty (no companies and no reason, for example when the research did not really run), the Fit summary now says No usable result instead of showing Skip. It has no verdict or gates, nobody is asked to decide on it, and it does not count as a fit summary for moving the event to Qualified. Run the fit check again. The Settings slot for the fit check must be type Workflow with its trigger address; saving it as an agent is refused with a message that says so."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS: dict = {}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: an empty fit check is not Skip', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
