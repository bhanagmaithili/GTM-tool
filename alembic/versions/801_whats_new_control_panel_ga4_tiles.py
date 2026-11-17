"""What's new: three weekly GA4 site tiles on the Be found motion (Rakesh, 17 Nov).

Revision ID: 801
Revises: 800
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "801"
down_revision = "800"
branch_labels = None
depends_on = None

VERSION = "v5.86-ga4tiles"
_NOTES = {
    "admin": "The Control panel's Be found motion has three new Results tiles fed by Google Analytics (GA4): demo requests on the site, leads on the site, and ROI calculator completions. Each is a weekly website count, as of the Sunday, over the last 7 days. They are site totals, not split by lead source: the CRM lead counts above them still say where each lead came from. A tile shows No value yet until the first weekly sync has run, and No source yet is never shown as zero.",
    "marketing": "The Control panel shows three weekly GA4 website counts on Be found: demo requests, leads and ROI calculator completions, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-ga4-tiles": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel GA4 site tiles', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
