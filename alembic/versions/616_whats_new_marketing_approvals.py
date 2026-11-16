"""What's new: Marketing task approvals, repeating tasks, My day's next tasks (M1b, 16 Nov).

Revision ID: 616
Revises: 615
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "616"
down_revision = "615"
branch_labels = None
depends_on = None

VERSION = "v5.41-mktapprove"
_NOTES = {
    "marketing": "A task with an approver is no longer finished when you tick it: it moves to Needs approval and the approver approves it or sends it back with a note. Tasks waiting for you show on Tasks and as a count on My day, which also lists your next five tasks. A weekly or monthly task makes its next one, due a week or a month after the last due date, once it is approved. The New task form now always shows Program and Channel (greyed out, with a hint, until an admin adds programs) and can be about an event as well as an account; Tasks can be filtered by Events. Nothing is sent.",
    "admin": "Marketing's My day has a Default approver box: the person the task form offers as the approver (Raghav until you choose). Approving or sending back is limited to the named approver and admins.",
}
_SIMULATIONS = {"marketing-approvals": ["marketing"], "marketing-approvals-admin": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Task approvals', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
