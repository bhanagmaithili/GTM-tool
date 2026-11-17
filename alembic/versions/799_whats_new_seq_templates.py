"""What's new: start a content sequence from a standard template (17 Nov 2026).

Revision ID: 799
Revises: 793
Create Date: 2026-11-17

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "799"
down_revision = "793"
branch_labels = None
depends_on = None

VERSION = "v5.84-seqtpl"
_NOTES = {
    "marketing": "Sequences has a New from template button: pick a content channel (pillar pages, blog articles, newsletter, founder posts and more) and the CRM makes a draft with the channel set, the steps and the head of marketing as approver. Nothing runs and nothing is sent until the draft is approved and an admin turns the runner on.",
    "admin": "Sequences has a New from template button for the content channels. It makes drafts only; the runner and agent switches stay as you set them.",
}
_SIMULATIONS = {"marketing-sequence-templates": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sequence templates', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
