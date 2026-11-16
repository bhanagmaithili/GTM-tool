"""What's new: Recotap ABM tier.

Revision ID: 728
Revises: 727
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "728"
down_revision = "727"
branch_labels = None
depends_on = None

VERSION = "v5.70-rtptier"
_NOTES = {
    "admin": "Settings > Integrations has a Recotap card with one switch, Off by default: when it is On, the daily send of accounts the CRM already makes to Recotap also carries each account's ABM tier. Off means that send is exactly what it was. Check what would be sent with the dry run first; turning it on is a decision for Rakesh.",
}
_SIMULATIONS = {"admin-recotap-tier": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Recotap ABM tier', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
