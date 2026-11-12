"""What's new: a partnerships rep's Watchtower is switched on at first connection (13 Nov).

Revision ID: 454
Revises: 453
Create Date: 2026-11-13

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "454"
down_revision = "453"
branch_labels = None
depends_on = None

VERSION = "v4.98-pautoon"
_ADMIN = "A partnerships rep's Watchtower is now switched on automatically the first time it connects to the CRM: LinkedIn sending shows them as on, in Auto, with their time zone from the Watchtower popup, so nobody has to switch them on in Settings > Agents & Workflows first. Watchtower 0.3.9 and later only reads their LinkedIn and never sends, so nothing is sent for them. It happens once: if you turn a partner rep off in the LinkedIn sending card afterwards, they stay off. Sales reps are not switched on this way, and the workspace's own LinkedIn sending switch still applies."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-partner-auto-on": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships reps are switched on at first connection', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
