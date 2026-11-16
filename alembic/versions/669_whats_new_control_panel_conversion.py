"""What's new: the Control panel shows where each motion's leads come from (Rakesh, 16 Nov).

Revision ID: 669
Revises: 668
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "669"
down_revision = "668"
branch_labels = None
depends_on = None

VERSION = "v5.70-ctrlconv"
_NOTES = {
    "admin": "Each motion page on the Control panel now has a Conversion section: where its leads come from, how each source is captured, whether it reaches the CRM, how many leads arrived this week, month or quarter, and a funnel from lead to meeting. Pick Edit plan to add a source or map it to a lead field (for example utm_source=linkedin) so its leads are counted. Steps that have no data yet say so instead of showing zero. Nothing is sent from here.",
    "marketing": "The Control panel's Conversion section is for marketing admins. Nothing changes in your own pages.",
}
_SIMULATIONS = {"marketing-control-panel-conversion": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel conversion', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
