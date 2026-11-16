"""What's new: the Marketing signals switch (16 Nov 2026).

Revision ID: 693
Revises: 692
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "693"
down_revision = "692"
branch_labels = None
depends_on = None

VERSION = "v5.64-signalsswitch"
_NOTES = {
    "admin": "Settings > Workspace > Agents > Intent tracking has a new Marketing signals switch, with a confirm. When on, replies uploaded under Newsletter replies become reply tasks, and Recotap rows show on the account timeline for everyone who can see the account. Nothing is sent. It is off until you turn it on.",
}
_SIMULATIONS = {"marketing-signals-switch": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing signals switch', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
