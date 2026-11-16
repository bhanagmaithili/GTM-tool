"""What's new: Marketing's Newsletter replies page (G-05, 16 Nov).

Revision ID: 652
Revises: 651
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "652"
down_revision = "651"
branch_labels = None
depends_on = None

VERSION = "v5.39-mktreplies"
_NOTES = {
    "marketing": "Newsletter replies: upload a CSV of who replied, check it first, and each reply shows on its account and becomes a task on Tasks. Press Acted on when you have followed up.",
    "admin": "Newsletter replies in Marketing: upload a CSV, each reply is a signal on its account and a Marketing task. It stays off until marketing signals are switched on in Intent settings.",
}
_SIMULATIONS = {"marketing-newsletter-replies": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Newsletter replies', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
