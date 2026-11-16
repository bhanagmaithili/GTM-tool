"""What's new: marketing tool connections (Brevo and G2) in Settings > Integrations, and the new Google numbers (switch OFF).

Revision ID: 726
Revises: 725
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "726"
down_revision = "725"
branch_labels = None
depends_on = None

VERSION = "v5.68-toolconn"
_NOTES = {
    "admin": "Settings > Integrations has new cards for Brevo, LinkedIn (page and ads), Reddit ads, Google Ads and YouTube: paste a read-only API key or token (it is never shown again), press Test connection and Dry run, then turn it on, and the CRM reads the numbers on a schedule with no upload (Brevo daily). It ships OFF and only reads. The Google sync also reads more now: return visits, key events per campaign, page views of each asset's page, whether each asset's page is indexed, and (once you enter the GA4 event name on the Google sync tab) finished ROI calculators. A number someone uploaded or typed is never overwritten.",
}
_SIMULATIONS = {"admin-tool-connections": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Tool connections', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
