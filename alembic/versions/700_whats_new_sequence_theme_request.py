"""What's new: a sequence can say what its theme task asks for.

Revision ID: 700
Revises: 699
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "700"
down_revision = "699"
branch_labels = None
depends_on = None

VERSION = "v5.46-mkttheme"
_NOTES = {
    "marketing": "A sequence now has a Theme request: the words its first task shows the person who gives the theme, like \"Pick this week's customer story and the angle\". Add it when you start a sequence, or open one and edit it. Left empty, the task keeps its usual wording. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-sequence-theme-request": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Theme request', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
