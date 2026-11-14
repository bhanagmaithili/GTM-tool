"""What's new: Prospects can be grouped by Accounts, the Accounts list with all its filters and actions (14 Nov).

Revision ID: 471
Revises: 470
Create Date: 2026-11-14

No schema change: a What's new row only. 468 (industry filter) is a placeholder; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "471"
down_revision = "470"
branch_labels = None
depends_on = None

VERSION = "v5.13-accts-tab"
_NOTE = "Prospects has a third way to look. In the Group switch, pick Accounts to see the Accounts list there, with all its filters (including Designation and Industry), checkboxes and actions, including Add to sequence. People and By account work as before, and each side keeps its own filters."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-prospects-accounts-tab": ["ae", "sdr", "partner"], "admin-prospects-accounts-tab": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Accounts on the Prospects page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
