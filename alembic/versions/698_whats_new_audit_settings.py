"""What's new: editing an audit's settings on the Control panel (Ask 8, 16 Nov 2026).

Revision ID: 698
Revises: 697
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "698"
down_revision = "697"
branch_labels = None
depends_on = None

VERSION = "v5.62-auditedit"
_NOTES = {
    "admin": "Each audit on the Control panel now has an Edit button: set its Studio agent id, mode and channel, and switch that one audit on or off without touching the others. Saving does not run anything.",
}
_SIMULATIONS = {"marketing-control-panel-audit-settings": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Audit settings', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
