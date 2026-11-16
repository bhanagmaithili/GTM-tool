"""What's new: the Marketing Control panel (Rakesh, 16 Nov).

Revision ID: 586
Revises: 585
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "586"
down_revision = "585"
branch_labels = None
depends_on = None

VERSION = "v5.50-ctrlpanel"
_NOTES = {
    "admin": "Marketing has a new Control panel tab, for marketing admins only: the marketing plan as motions, channels and action items. Open it to see where each motion stands, what needs approval, what is overdue and who has the most open, then open a motion for its channels and action items. It only reads for now; nothing is sent and nothing is changed from there. Other people do not see the tab.",
    "marketing": "Marketing's Control panel is for marketing admins only. Your tasks show in your own My day and Tasks, as before.",
}
_SIMULATIONS = {"marketing-control-panel": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing Control panel', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
