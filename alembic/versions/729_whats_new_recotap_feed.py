"""What's new: Recotap numbers.

Revision ID: 729
Revises: 728
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "729"
down_revision = "728"
branch_labels = None
depends_on = None

VERSION = "v5.71-rtpfeed"
_NOTES = {
    "admin": "Settings > Integrations has a Recotap card for the daily numbers: when it is On, after the daily Recotap pull the CRM writes accounts scored, Hot, Warm, engaged and the average score into the Control panel numbers (and, if marketing signals are on, one signal per account activity). It is Off by default and nothing is written until it is turned on. Nothing is ever sent to Recotap by it.",
}
_SIMULATIONS = {"admin-recotap-feed": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Recotap numbers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
