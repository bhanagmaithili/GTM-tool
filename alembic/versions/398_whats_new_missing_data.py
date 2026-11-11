"""What's new: a campaign's People tab counts people missing a phone or LinkedIn, and admins can re-enrich them (12 Nov).

Revision ID: 398
Revises: 397
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "398"
down_revision = "397"
branch_labels = None
depends_on = None

VERSION = "v4.80-missingdata"
_SEEN = "On a campaign's People tab, next to the email check, you now see how many of its people are missing a phone number and how many are missing a LinkedIn address. Press either count to list just those people."
_ADMIN = _SEEN + " Admins also get a Re-enrich button: it shows how many people it would look up and the most Apollo could cost, then looks them up in the background (MoltSets first, Apollo for what is still blank) and shows how many it found and how many are still missing."
_NOTES = {"ae": _SEEN, "sdr": _SEEN, "partner": _SEEN, "admin": _ADMIN}
_SIMULATIONS = {"campaign-missing-phone-linkedin": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Missing phones and LinkedIn on a campaign', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
