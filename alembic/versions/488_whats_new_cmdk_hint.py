"""What's new: the Ctrl+K box hints at the settings search (14 Nov).

Revision ID: 488
Revises: 487
Create Date: 2026-11-14

No schema change: a What's new row only. Number from CRM Agent; Build renumbers on assembly.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "488"
down_revision = "487"
branch_labels = None
depends_on = None

VERSION = "v5.18-cmdk-hint"
_REP = "The Ctrl+K (Cmd+K) box now always shows how to search settings: press / and type a word. When a search finds nothing, it offers 'Search settings for ...' so you can look there with one click."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-cmdk-settings-hint": ["ae", "sdr", "partner"], "admin-cmdk-settings-hint": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Find settings from Ctrl+K", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
