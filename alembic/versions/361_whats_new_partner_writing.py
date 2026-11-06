"""What's new: Partnerships has its own word limits and tone in the writing rules (6 Nov).

Revision ID: 361
Revises: 360
Create Date: 2026-11-06

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "361"
down_revision = "360"
branch_labels = None
depends_on = None

VERSION = "v4.66-p-write"
_ADMIN = "Settings → Writing rules now has Partnerships' own word limits (they start the same as Sales') and a Partnerships tone line, given to the agent for Partnerships drafts: peer to peer, not a pitch. The banned list and the other rules stay shared."
_PARTNER = "Partnerships drafts are now written peer to peer, as one partner to another, and are checked against Partnerships' own word limits. Anything that breaks a rule is marked on the card and never stops you sending."
_NOTES = {"admin": _ADMIN, "partner": _PARTNER}
_SIMULATIONS = {"admin-partner-writing": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships writing rules', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
