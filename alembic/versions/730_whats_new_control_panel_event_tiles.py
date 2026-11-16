"""What's new: Control panel tiles can count one event (Rakesh, 17 Nov).

Revision ID: 730
Revises: 729
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "730"
down_revision = "729"
branch_labels = None
depends_on = None

VERSION = "v5.80-eventtiles"
_NOTES = {
    "admin": "A CRM records tile on the Control panel can now count one event: its checklist items done, the accounts on its list, the meetings on those accounts in the 30 days from the event start, or its spend. Pick CRM records, choose the reader and then the event. Spend is one currency only and shows the Events budget when it is set; a checklist that does not exist yet shows no value, not zero. Partnerships events are never counted.",
    "marketing": "Event tiles are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-event-tiles": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel event tiles', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
