"""What's new: a LinkedIn step looks for a known address before saying there is none (15 Nov).

Revision ID: 555
Revises: 554
Create Date: 2026-11-15

No schema change: a What's new row only. Number and parent are placeholders for Build to renumber on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "555"
down_revision = "554"
branch_labels = None
depends_on = None

VERSION = "v5.24-known-li"
_NOTE = "A LinkedIn step no longer says there is no address when the CRM already has one. If another record of the same person at the account holds their LinkedIn page, the card offers it with Use it or Not them, before any search. The small LinkedIn icon now says Has a LinkedIn link (not a public profile) and opens it for a Sales Navigator or member-id address, instead of No LinkedIn address."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE}
_SIMULATIONS = {"rep-known-linkedin": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Known LinkedIn address', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
