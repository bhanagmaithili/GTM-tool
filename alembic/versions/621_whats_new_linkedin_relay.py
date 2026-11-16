"""What's new: LinkedIn lead form rows can also reach the lead inbox (16 Nov 2026).

Revision ID: 621
Revises: 620
Create Date: 2026-11-16

No schema change: a What's new row only (admin; every switch it mentions is OFF). The number is a placeholder until Build renumbers it onto its train.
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

VERSION = "v5.43-lirelay"
_ADMIN = "Settings, Lead routing, Lead automation has a new switch, off: Also bring LinkedIn lead form leads into the inbox. With it on, a row the LinkedIn lead sheet posts also becomes a lead in the Lead inbox with its campaign, one lead per sheet row, and is qualified and followed up like any other. The sheet's own handling is unchanged. Nothing is sent."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-linkedin-relay": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn lead forms', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
