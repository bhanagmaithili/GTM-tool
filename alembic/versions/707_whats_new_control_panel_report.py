"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 707
Revises: 706
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "707"
down_revision = "706"
branch_labels = None
depends_on = None

VERSION = "v5.76-ctrlreport"
_NOTES = {
    "admin": "Each motion page on the Control panel now has a Report section: choose what its report holds (verdict, done and overdue by owner, items waiting for approval, escalations) and who it is for. The Overview has a Friday review summary: for each motion, done, due and overdue by owner, what is waiting for approval and for how long, what is more than 7 days late, and whether the verdict is due for review. It is read on the page; nothing is sent by email.",
    "marketing": "Reports are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-report": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel reports', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
