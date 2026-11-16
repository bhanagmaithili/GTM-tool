"""What's new: an experiment can have a name, two groups to compare and a CRM measure.

Revision ID: 736
Revises: 735
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "736"
down_revision = "735"
branch_labels = None
depends_on = None

VERSION = "v5.51-mktexpgroups"
_NOTES = {
    "admin": "In the Control panel an experiment can now have a name, two groups to compare (each with a label and the page addresses that belong to it) and a CRM measure, demo leads by landing page. Each group shows its GA4 sessions and its demo leads over the experiment's dates, or No source yet when there is no number. Nothing is sent.",
}
_SIMULATIONS = {"marketing-experiment-groups": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Compare groups', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
