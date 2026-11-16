"""What's new: the Control panel keeps experiments (CP1e, 16 Nov 2026).

Revision ID: 621
Revises: 620
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "621"
down_revision = "620"
branch_labels = None
depends_on = None

VERSION = "v5.61-ctrlexp"
_NOTES = {
    "admin": "Each motion on the Control panel now has an Experiments section. Write down what you believe (the hypothesis), what you changed, the dates, the metric you will watch and who owns it; when it ends, record the result and a decision (adopt, drop, extend or repeat). Setting a decision needs the result, and every change keeps a history you can open. Nothing is sent from here.",
}
_SIMULATIONS = {"marketing-control-panel-experiments": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel experiments', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
