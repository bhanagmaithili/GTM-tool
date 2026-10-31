"""Prospecting scope and two-part run (spec 31.17): who's held at the start, when they were let go, and hold-by-owner replacing the wait for a rep's sheet.

Revision ID: 206
Revises: 205
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "206"
down_revision = "205"
branch_labels = None
depends_on = None

_NOTES = {"admin": "Prospecting now covers open deals before POC as well as assigned accounts with no deal. You can hold accounts by owner when you start it, and release them when their sheets are in."}


def upgrade() -> None:
    op.add_column("migration_settings", sa.Column("held_user_ids", JSONB(), nullable=False, server_default="[]"))
    op.add_column("migration_settings", sa.Column("held_released_at", sa.DateTime(), nullable=True))
    op.add_column("migration_settings", sa.Column("held_released_by", UUID(as_uuid=True), nullable=True))
    op.drop_column("migration_account_plan", "waits_for_sheet")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, 'v3.3', :at, 'Two-part prospecting run', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps(["admin-two-part-prospecting"]), "personas": json.dumps({"admin-two-part-prospecting": ["admin"]})},
    )


def downgrade() -> None:
    op.execute("DELETE FROM release WHERE version = 'v3.3'")
    op.add_column("migration_account_plan", sa.Column("waits_for_sheet", sa.Boolean(), nullable=False, server_default=sa.false()))
    # What's held was simply waiting, and an enrichment was what fill used to mean.
    op.execute("UPDATE migration_account_plan SET waits_for_sheet = true, status = 'planned' WHERE status = 'held'")
    op.execute("UPDATE migration_account_plan SET mode = 'fill' WHERE mode = 'enrich'")
    op.drop_column("migration_settings", "held_released_by")
    op.drop_column("migration_settings", "held_released_at")
    op.drop_column("migration_settings", "held_user_ids")
