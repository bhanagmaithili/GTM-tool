"""What's new: find any setting with / in Ctrl+K (12 Nov).

Revision ID: 447
Revises: 446
Create Date: 2026-11-12

Rakesh, 12 Nov: Settings has grown; a / search in the command palette finds a section, sub-section or setting and opens it.
No schema change: a What's new row only. Number from CRM Agent; Build renumbers on assembly.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "447"
down_revision = "446"
branch_labels = None
depends_on = None

VERSION = "v4.89-find"
_REP = 'You can now find any setting without knowing where it lives. Press Ctrl+K (Cmd+K on a Mac), type / and a word, for example /signature or /warm-up, and pick the result: the Settings page opens, scrolls to that exact setting and highlights it. The Search settings box on the Settings page finds single settings the same way. You only see settings you are allowed to open.'
_ADMIN = "You can now find any setting without knowing where it lives. Press Ctrl+K (Cmd+K on a Mac), type / and a word, for example /signature or /warm-up, and pick the result: the Settings page opens, scrolls to that exact setting and highlights it. The Search settings box on the Settings page finds single settings the same way. You only see settings you are allowed to open. That includes the admin and workspace settings, down to the sub-section and each setting's name."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-find-a-setting": ["ae", "sdr", "partner"], "admin-find-a-setting": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Find any setting with /", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
