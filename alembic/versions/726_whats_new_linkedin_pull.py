"""What's new: pull LinkedIn lead form leads (17 Nov 2026).

Revision ID: 726
Revises: 725
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "726"
down_revision = "725"
branch_labels = None
depends_on = None

VERSION = "v5.82-lipull"
_NOTES = {
    "admin": "Settings > Lead automation has a new switch, Pull LinkedIn lead form leads. When on and LinkedIn is connected, lead form leads are added to the lead inbox with their campaign and form name. It is off until you turn it on. Nothing is sent.",
}
_SIMULATIONS = {"lead-linkedin-pull": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn lead form pull', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
