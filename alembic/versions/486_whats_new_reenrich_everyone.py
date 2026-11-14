"""What's new: an admin's campaign Re-enrich asks everyone selected, with a dollar estimate (14 Nov, R22).

Revision ID: 486
Revises: 485
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent from CRM Agent/Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "486"
down_revision = "485"
branch_labels = None
depends_on = None

VERSION = "v5.18-reenrich"
_NOTES = {"admin": 'Re-enrich on a campaign now looks up everyone you selected for a phone, LinkedIn and email. It no longer leaves out people below Director, people looked up in the last day, or people tried with nothing found, and the Try again anyway box is gone. The estimate now also shows about what it could cost in dollars (up to 6 Apollo credits a person, about 6 cents). Someone another admin is already looking up is still skipped so nobody is asked twice at once.'}
_SIMULATIONS = {"admin-reenrich-everyone": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Re-enrich asks everyone', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
