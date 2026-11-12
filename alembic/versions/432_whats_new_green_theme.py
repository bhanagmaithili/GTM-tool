"""What's new: the CRM's new green look (12 Nov).

Revision ID: 432
Revises: 431
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "432"
down_revision = "431"
branch_labels = None
depends_on = None

VERSION = "v4.88-green"
_REP = "The CRM has a new look in Beacon's green. Green now marks your main buttons, the page you are on in the menu, links and the row you select; the menu is a calm light green-grey with orange count badges; table headers sit on a green line. Red, amber and status meanings are unchanged, and nothing works differently."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-green-theme": ["ae", "sdr", "partner"], "admin-green-theme": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A new look in Beacon''s green', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
