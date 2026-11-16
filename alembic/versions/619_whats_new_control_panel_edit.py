"""What's new: the Control panel can edit the plan and keep the verdict (Rakesh, 16 Nov).

Revision ID: 617
Revises: 616
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "619"
down_revision = "618"
branch_labels = None
depends_on = None

VERSION = "v5.60-ctrledit"
_NOTES = {
    "admin": "On the Control panel you can now change the plan and say whether each motion is working. Pick Edit plan on a motion to add or change a channel, reassign its owner, park or restart it, add an action item, or move one to a new owner or date: the owner finds it in their own My day and Tasks. Set the verdict (Working, Too early to call, Not working yet) with a reason; it is logged with who and when in the new Review log, and every change keeps a history you can open. Nothing is sent from here.",
    "marketing": "The Control panel's plan edits are for marketing admins. If a new action item or a new owner or date lands on you, you will see it in your My day and Tasks as usual.",
}
_SIMULATIONS = {"marketing-control-panel-edit": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel edits and verdict', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
