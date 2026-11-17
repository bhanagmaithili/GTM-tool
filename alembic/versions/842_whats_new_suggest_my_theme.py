"""What's new: Suggest for my theme. On Pillar pages the owner types a theme and the Marketing agent suggests ideas that serve it.

Revision ID: 842
Revises: 841
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "842"
down_revision = "841"
branch_labels = None
depends_on = None

VERSION = "v5.62-mkttheme"
_NOTES = {
    "marketing": "On Backlog, the Pillar pages tab has a new box: Suggest for my theme. Type the theme you have in mind and the Marketing agent brings back ideas that all serve it, each with its evidence links. They arrive as Suggested; you accept, edit or reject them. Nothing is accepted for you. It works once the agent is switched on.",
    "admin": "Backlog, Pillar pages: Suggest for my theme sends the owner's typed theme (up to 300 characters) to the Marketing agent, which answers with ideas that serve it. The slot is still switched off in Settings until you turn it on. Ideas arrive as Suggested; nothing is accepted automatically.",
}
_SIMULATIONS = {"marketing-suggest-my-theme": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Suggest my theme', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
