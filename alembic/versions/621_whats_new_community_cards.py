"""What's new: Community cards in the Marketing menu (P-17).

Revision ID: 621
Revises: 620
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "621"
down_revision = "620"
branch_labels = None
depends_on = None

VERSION = "v5.44-mktcommun"
_NOTES = {
    "marketing": "New in the Marketing menu: Community. Add a question you spotted on Reddit, Slack, LinkedIn or a forum, with the link, the question and a suggested reply, and name who answers it. They get a task. When they have replied, Mark as answered with the link to the reply, or skip it. The page counts what was answered each week. Nothing is posted from the CRM.",
    "admin": "Community cards add no setting and no permission. Admins can change any card and mark it answered.",
}
_SIMULATIONS = {"marketing-community": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Community cards', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
