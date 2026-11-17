"""What's new: a review ask goes only to customers with a Closed Won deal at least 90 days old (a rule an admin can change or switch off).

Revision ID: 895
Revises: 834
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "895"
down_revision = "863"
branch_labels = None
depends_on = None

VERSION = "v5.70-mktwon"
_NOTES = {
    "marketing": "The monthly review ask now goes only to customers who have given a reference permission AND have a Closed Won deal at least 90 days old. The list of customers who may be asked says why each one is on it. Nothing is sent by this check.",
    "admin": "Review ask settings has a new Closed Won rule: on by default, 90 days. Change the number of days or switch the rule off in Review ask settings. The monthly check still only drafts; nothing is sent.",
}
_SIMULATIONS = {"marketing-review-ask-won-rule": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review ask rule', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
