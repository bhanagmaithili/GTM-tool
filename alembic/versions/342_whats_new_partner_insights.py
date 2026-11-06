"""What's new: Partnerships Analytics and Plan, and Training in the Partnerships menu (6 Nov).

Revision ID: 342
Revises: 341
Create Date: 2026-11-06

No schema change: a What's new row only. Partnerships batch 1 (spec 46.9): partner Analytics, the team Plan with its $1.18M target, Training.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "342"
down_revision = "341"
branch_labels = None
depends_on = None

VERSION = "v4.56-p-insights"
_PARTNER = (
    "Partnerships has Analytics (partners sourced and approved, first meetings, partners at each stage, pilots, signed, enabled, and what partners brought into Sales) "
    "and Plan (the team's $1.18M target from 32 deals, Nov 2026 to Jul 2027, with the deals that count). Training is in the Partnerships menu too."
)
_NOTES = {"partner": _PARTNER, "admin": _PARTNER}
_SIMULATIONS = {"partner-analytics": ["partner"], "partner-plan": ["partner"], "partner-pipeline": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships Analytics and Plan', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
