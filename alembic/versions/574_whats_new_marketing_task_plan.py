"""What's new: Marketing tasks carry the plan (Rakesh, 16 Nov).

Revision ID: 574
Revises: 573
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "574"
down_revision = "573"
branch_labels = None
depends_on = None

VERSION = "v5.40-mktplan"
_NOTES = {
    "marketing": "A Marketing task can now carry more of the plan: pick its program and then a channel under it, who approves it, what done means, and whether it repeats every week or month. These show on the task as tags and are for the whole team to read. Nothing is sent, and approving and repeating arrive in the next update.",
    "admin": "Marketing tasks now have program, channel, approver, done-when and repeats fields. The channels under each program are edited in Settings under Fields & options (Marketing programs), where each program can list its own channels.",
}
_SIMULATIONS = {"marketing-task-plan": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Task plan fields', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
