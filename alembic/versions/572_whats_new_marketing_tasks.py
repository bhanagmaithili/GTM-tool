"""What's new: Marketing tasks that stand alone (Rakesh, 16 Nov).

Revision ID: 572
Revises: 571
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "572"
down_revision = "571"
branch_labels = None
depends_on = None

VERSION = "v5.38-mkttasks"
_NOTES = {
    "marketing": "You can now add a task that is not about a prospect, a deal or an account: on Tasks in the Marketing workspace, choose New task, say what needs doing, when, and who it is for. You can link it to an account and, once your admin has set up the list, file it under a program. Event checklist tasks owned by marketing now show in your Marketing My day and Tasks too. Nothing is sent.",
    "admin": "Marketing tasks can now stand alone, with an optional program from a list you edit in Settings under Fields & options (Marketing programs, empty to start). Event checklist tasks owned by marketing now land in the Marketing workspace instead of Sales.",
}
_SIMULATIONS = {"marketing-standalone-task": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing tasks', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
