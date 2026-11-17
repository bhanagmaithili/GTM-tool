"""What's new: import the organiser's booth scan file (18 Nov).

Revision ID: 855
Revises: 854
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "855"
down_revision = "854"
branch_labels = None
depends_on = None

VERSION = "v5.83-evscans"
_NOTE = "On an event's Leads tab, people who work event leads now have Import scan file: choose the organiser's badge-scan CSV and Check the file first (nothing is saved), then import. Each scan becomes a lead tagged with the event, so it counts under Scanned badges and Booth conversations, and a scan whose company is not in the CRM is listed under Scans not in the CRM. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-booth-scans": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: import the organiser''s scan file', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
