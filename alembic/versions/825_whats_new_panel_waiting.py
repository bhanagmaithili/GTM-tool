"""What's new: the Control panel's 'Waiting for approval' follows My day (Rakesh, 17 Nov).

Revision ID: 825
Revises: 824
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "825"
down_revision = "824"
branch_labels = None
depends_on = None

VERSION = "v5.98-panelwait"
_NOTES = {
    "admin": "On the Control panel, the list that said Needs approval now says Waiting for approval, and it counts the same things My day counts: tasks waiting for their approver plus content pieces in review. Before, the panel counted only finished tasks with an approver and no approval, so it could show none while My day showed approvals waiting. The Friday summary lists waiting content pieces too.",
    "marketing": "The Control panel's approvals list is now called Waiting for approval and matches My day, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-waiting": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel: Waiting for approval', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
