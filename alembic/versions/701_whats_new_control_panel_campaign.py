"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 701
Revises: 700
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "701"
down_revision = "700"
branch_labels = None
depends_on = None

VERSION = "v5.72-ctrlcamp"
_NOTES = {
    "admin": "A Campaign action item on the Control panel can now point at an outreach campaign or a marketing run (a read-only link: nothing changes there). Mark as posted now waits until a Content item's draft is approved in Review and send, so a posted link cannot skip the sign-off.",
    "marketing": "Campaign links and the posting rule are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-campaign": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel campaign link', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
