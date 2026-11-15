"""What's new: the Marketing workspace opens (15 Nov).

Revision ID: 547
Revises: 546
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Deploy renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "547"
down_revision = "546"
branch_labels = None
depends_on = None

VERSION = "v5.20-mkt-ws"
_NOTES = {
    "marketing": "You now have a Marketing workspace, with its own dashboard and Marketing inbound. You can look at Sales and Partnerships accounts, prospects and pipelines, but you can't change them. Switch workspace from the switcher at the top of the sidebar.",
    "partner": "Partnerships now has its own teal accent colour, so you can tell at a glance which workspace you're in. Nothing else changes.",
    "admin": "The Marketing workspace now opens in the workspace switcher at the top of the sidebar. Marketing people land there; everyone else stays where they were.",
}
_SIMULATIONS = {"marketing-workspace": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Your Marketing workspace', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
