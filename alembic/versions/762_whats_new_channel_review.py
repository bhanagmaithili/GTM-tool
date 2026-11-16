"""What's new: the weekly and monthly channel review for marketing admins.

Revision ID: 762
Revises: 761
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "762"
down_revision = "761"
branch_labels = None
depends_on = None

VERSION = "v5.82-mktreview"
_NOTES = {
    "marketing": "Marketing, Channel review is one page for the Friday review: for each channel owner, the results against target with when they were read, the open audit findings, what was posted this week with its links and what is overdue. There is a Weekly and a Monthly view, a Review notes box that is kept for the period, and action items you give to an owner, which become a task on their list and one bell. The backlog section counts what was accepted and rejected and says when a channel is running low, and shows what the intelligence agent suggested against what was accepted. An admin can press Start weekly reviews to give each channel owner a repeating Friday weekly review and monthly review task; it only happens when pressed, and once per owner. Looking at the page changes nothing and sends nothing.",
}
_SIMULATIONS = {"marketing-channel-review": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Channel review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
