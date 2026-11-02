"""The What's new note for Analytics from sourcing to won.

Revision ID: 220
Revises: 219
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "220"
down_revision = "219"
branch_labels = None
depends_on = None

VERSION = "v4.1-analytics"
_NOTES = {
    "ae": "Analytics is now My numbers: what you did, what came back, what's waiting on you, your open deals and your attainment. Nobody else's numbers are on it.",
    "sdr": "Analytics is now My numbers: what you did, what came back, what's waiting on you and the deals you sourced. Nobody else's numbers are on it.",
    "admin": "Analytics now runs from sourcing to won: a Funnel home, tabs for Sourcing, Accounts, Prospecting, Activity and Deals, and a tag on each step saying how far to trust it. Imported Instantly history and test deals no longer count, so email numbers for past months are lower.",
    "annie": "Analytics now opens on Sourcing, with what's waiting on you by motion and source. Accounts and Prospecting beside it show who holds what and whether the people are there.",
}
_SIMULATIONS = {"analytics-home": ["admin", "annie"], "analytics-my-numbers": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Analytics, from sourcing to won', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
