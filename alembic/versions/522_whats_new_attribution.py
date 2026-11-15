"""What's new: Lead attribution card on the Marketing dashboard (15 Nov, marketing M2).

Revision ID: 522
Revises: 521
Create Date: 2026-11-15

No schema change: a What's new row only. Number and parent from CRM Agent/Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "522"
down_revision = "521"
branch_labels = None
depends_on = None

VERSION = "v5.31-attrib"
_NOTES = {'ae': 'The Marketing dashboard under Insights has a new Lead attribution card under the channel table. Pick Source, Medium, Campaign or Content to see which UTM values brought leads that turned into demos and wins. Leads that came in without UTM fields sit in a Not tracked row. Your leads and accounts are unchanged.', 'sdr': 'The Marketing dashboard under Insights has a new Lead attribution card under the channel table. Pick Source, Medium, Campaign or Content to see which UTM values brought leads that turned into demos and wins. Leads that came in without UTM fields sit in a Not tracked row. Your leads and accounts are unchanged.', 'admin': 'The Marketing dashboard under Insights has a new Lead attribution card under the channel table. Pick Source, Medium, Campaign or Content to see how many leads each UTM value brought, and how many were assigned, touched, reached a demo or were won. Leads that came in without UTM fields sit in a Not tracked row, so the totals match the funnel above. Until senders add UTM fields to their forms and imports, everything reads Not tracked. Nothing else changed.', 'annie': 'The Marketing dashboard under Insights has a new Lead attribution card under the channel table. Pick Source, Medium, Campaign or Content to see how many leads each UTM value brought, and how many were assigned, touched, reached a demo or were won. Leads that came in without UTM fields sit in a Not tracked row, so the totals match the funnel above. Until senders add UTM fields to their forms and imports, everything reads Not tracked. Nothing else changed.'}
_SIMULATIONS = {'rep-lead-attribution': ['ae', 'sdr'], 'admin-lead-attribution': ['admin', 'annie']}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead attribution', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
