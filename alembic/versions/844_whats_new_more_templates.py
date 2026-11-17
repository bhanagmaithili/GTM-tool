"""What's new: two more sequence templates and a Newsletter approval chain. Partner directories and Analysts and PR can be started from a template.

Revision ID: 844
Revises: 843
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "844"
down_revision = "843"
branch_labels = None
depends_on = None

VERSION = "v5.62-mkttpl"
_NOTES = {
    "marketing": "New sequence from a template now also offers Partner directories and marketplaces and Analysts and PR. A draft is made with its channel set; nothing runs and nothing is sent. Newsletter issues now have their own approval steps: writer check, then head of marketing.",
    "admin": "Suggested chains in Approval settings now include a Newsletter chain (writer, then head). The Newsletter sequence template makes newsletter pieces, so a LinkedIn post tool never offers them. Two new templates: Partner directories and marketplaces, Analysts and PR. Nothing is switched on by them.",
}
_SIMULATIONS = {"marketing-more-templates": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'More templates', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
