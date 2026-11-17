"""What's new: a Website fix made from an audit finding shows the finding and closes when the audit no longer finds it.

Revision ID: 834
Revises: 833
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "834"
down_revision = "833"
branch_labels = None
depends_on = None

VERSION = "v5.61-mktsitefix"
_NOTES = {
    "marketing": "A Website fix can now be made from an audit finding. The piece shows the finding (what it found and the page it is about). When a later audit no longer finds it, the fix is closed and says so in its history. Nothing is published or sent.",
    "admin": "Website fixes made from audit findings: one draft per open finding, closed with a note when the audit no longer finds it. Nothing is published or sent.",
}
_SIMULATIONS = {"marketing-site-fix-finding": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Website fix link', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
