"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 677
Revises: 676
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "677"
down_revision = "676"
branch_labels = None
depends_on = None

VERSION = "v5.71-ctrlitems"
_NOTES = {
    "admin": "Action items on the Control panel now carry a type (Task, Content, Campaign, Event checklist item, Conversion fix), a source (Person, Audit finding, Sequence, Checklist) and a status (To do, In review, Needs approval, Blocked, Ready to post). A Content item also opens a draft in Review and send for its owner. Mark as posted closes the item and keeps the link to where it went live. Nothing is sent from here.",
    "marketing": "Action items on the Control panel are for marketing admins. Your own Tasks and Review and send pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-items": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel action items', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
