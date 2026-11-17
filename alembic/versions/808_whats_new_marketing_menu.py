"""What's new: the Marketing menu is ten items with tabs (17 Nov).

Revision ID: 808
Revises: 807
Create Date: 2026-11-17

No schema change: a What's new row only. Placeholder number: Build renumbers on assembly.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "808"
down_revision = "807"
branch_labels = None
depends_on = None

VERSION = "v5.71-mktmenu"
_NOTE = "The Marketing menu is shorter: ten items. Plan, Leads, Events and Customers & advocacy now open with tabs along the top for their pages (Tasks is a tab of My day, Booth capture and Spend are tabs of Events). Finance (Approvals, Event spend) shows only for Finance and admins. Nothing moved to another address: every old link still works."
_NOTES = {"marketing": _NOTE, "marketing_head": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"marketing-menu-tabs": ["marketing", "marketing_head", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "title": "A shorter Marketing menu", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
