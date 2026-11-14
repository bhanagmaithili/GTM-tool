"""What's new: the LinkedIn icon on a prospect and in the lists opens their profile (14 Nov).

Revision ID: 508
Revises: 507
Create Date: 2026-11-14

No schema change: a What's new row only. 508 is a placeholder; Build renumbers.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "508"
down_revision = "507"
branch_labels = None
depends_on = None

VERSION = "v5.23-li-link"
_NOTE = "The LinkedIn icon on a person's page (next to Call and Email) and in the Prospects lists now opens their LinkedIn profile in a new tab. It no longer opens a message box, and the separate LinkedIn profile link under the name is gone (the LinkedIn row in the details stays). Log a LinkedIn touch is unchanged, and the LinkedIn message from Review & send, or from a task with its text filled in, works exactly as before. The icon is still hidden when there is no LinkedIn address or the person is Do not contact."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-linkedin-plain-link": ["ae", "sdr", "partner"], "admin-linkedin-plain-link": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The LinkedIn icon opens the profile', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
