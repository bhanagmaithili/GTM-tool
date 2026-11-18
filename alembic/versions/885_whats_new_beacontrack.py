"""What's new: a BeaconTrack card in Settings > Integrations (18 Nov).

Revision ID: 885
Revises: 880
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "885"
down_revision = "880"
branch_labels = None
depends_on = None

VERSION = "v5.99-beacontrk"
_NOTES = {
    "admin": "Settings > Integrations has a BeaconTrack (AI answers) card. Paste the Supabase project URL and the publishable (anon) key, press Test connection to see which tables BeaconTrack exposes, then type the prompts and answers table names and save. Once you turn it on, it reads once a week (read only) and fills the AI answers numbers per engine: mentions, citations, prompts checked and share of voice. A secret (service_role) key is refused, a number someone typed for the same day wins, and nothing is ever written to BeaconTrack. It is Off until you turn it on.",
}
_SIMULATIONS = {"admin-beacontrack": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'BeaconTrack connection', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
