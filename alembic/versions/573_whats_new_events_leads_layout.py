"""What's new: the event Leads tab fits a phone and shows dates and ratings clearly (Rakesh, 16 Nov).

Revision ID: 573
Revises: 572
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "573"
down_revision = "572"
branch_labels = None
depends_on = None

VERSION = "v5.45-evleads2"
_NOTE = "The Leads tab on an event now fits a phone: each lead is its own card with the person, company, rating, status, next step and when it was captured, all readable without scrolling sideways. On a wide screen it is still a table. Ratings show as a coloured badge with the word Hot, Warm or Cold, and dates read like 4 Dec instead of a code. It is still read-only and nothing is sent."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-leads-layout": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event leads layout', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
