"""What's new: the Google sync moved to Settings > Integrations.

Revision ID: 730
Revises: 729
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "730"
down_revision = "729"
branch_labels = None
depends_on = None

VERSION = "v5.72-googlemove"
_NOTES = {
    "admin": "The Google sync is no longer a tab on the Control panel: it is now the card Google (Search Console + GA4) in Settings > Integrations, next to Brevo and G2. The key you already saved is kept; the key box, Test connection, Dry run, Fill past weeks, Turn on and the calculator event name work as before. The Control panel keeps only the Last synced line on the tiles it feeds. All tool keys now live in Settings > Integrations.",
}
_SIMULATIONS = {"admin-google-moved": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Google sync moved', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
