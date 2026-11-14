"""What's new: Marketing inbound opens on the lead inbox, and the marketing numbers are the Marketing dashboard under Insights (14 Nov, R21 release 1).

Revision ID: 486
Revises: 485
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent from CRM Agent/Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "486"
down_revision = "485"
branch_labels = None
depends_on = None

VERSION = "v5.19-mkt-split"
_NOTES = {'ae': 'Marketing inbound now opens on the lead inbox, with Accounts and Prospects links at the top. The marketing numbers (funnel, pickup queue, channel table, pipeline) moved to a new Marketing dashboard under Insights. Nothing about leads or accounts changed; only where you find things.', 'sdr': 'Marketing inbound now opens on the lead inbox, with Accounts and Prospects links at the top. The marketing numbers (funnel, pickup queue, channel table, pipeline) moved to a new Marketing dashboard under Insights. Nothing about leads or accounts changed; only where you find things.', 'admin': 'Marketing inbound now opens on the lead inbox, with Accounts and Prospects links at the top. The marketing numbers (funnel, pickup queue, channel table, pipeline) moved to a new Marketing dashboard under Insights. Nothing about leads or accounts changed; only where you find things.', 'annie': 'Marketing inbound now opens on the lead inbox, with Accounts and Prospects links at the top. The marketing numbers (funnel, pickup queue, channel table, pipeline) moved to a new Marketing dashboard under Insights. Nothing about leads or accounts changed; only where you find things.'}
_SIMULATIONS = {'rep-marketing-screens': ['ae', 'sdr'], 'admin-marketing-screens': ['admin', 'annie']}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing dashboard', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
