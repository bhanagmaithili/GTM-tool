"""What's new: Zoom webinars card in Settings > Integrations, with a Refresh button (switch OFF).

Revision ID: 727
Revises: 726
Create Date: 2026-11-17

No schema change: a What's new row only. PLACEHOLDER number (next free after 726 on origin/m2-tool-sync); Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "727"
down_revision = "726"
branch_labels = None
depends_on = None

VERSION = "v5.69-zoom"
_NOTES = {
    "admin": "Settings > Integrations has a Zoom (webinars) card: enter the account id, client id and client secret of a Zoom Server-to-Server app (the secret is never shown again), press Test connection and Dry run, then turn it on. Every day the CRM reads the last 30 days of webinars into the webinar numbers and brings registrants and attendees in as event leads of the matching webinar event (same name and day). They wait in the lead inbox like any lead, nobody is emailed, and nobody is added twice. Refresh runs it now. It ships OFF and only reads from Zoom.",
}
_SIMULATIONS = {"admin-zoom-webinars": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Zoom webinars', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
