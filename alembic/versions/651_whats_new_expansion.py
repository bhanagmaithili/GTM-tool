"""What's new: Expansion in the Marketing menu (P-13).

Revision ID: 651
Revises: 650
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "651"
down_revision = "650"
branch_labels = None
depends_on = None

VERSION = "v5.45-mktexpand"
_NOTES = {
    "marketing": "New under Customers: Expansion. Record a go-live, a milestone or a renewal on a customer. A go-live raises a play card that you accept, or decline with a reason, and gives you a task. Check for new customers looks at the Closed Won deals and adds the go-lives that are missing. Nothing is sent and no deal changes.",
    "admin": "Marketing now has Customers > Expansion: milestones on customer accounts and a play card for each go-live. An admin can turn on a daily look at Closed Won deals (off until you do). No permissions change.",
}
_SIMULATIONS = {"marketing-expansion": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Expansion plays', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
