"""What's new: calls, emails and LinkedIn touches count only on accounts you currently own (Rakesh, 15 Nov).

Revision ID: 531
Revises: 530
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "531"
down_revision = "530"
branch_labels = None
depends_on = None

VERSION = "v5.24-touchowner"
_REP = "Your calls, emails, LinkedIn touches, people reached, responded and campaign sends now count only on accounts where you are the account's AE or SDR today. A touch on an account someone else owns counts for nobody, and a touch on an account nobody owns shows as Unassigned. This is worked out when you open the page, so past weeks follow today's owners and some of your older numbers go down. Each list now shows the account owner and why a row counts."
_ADMIN = "Activity, My numbers, the funnel, the weekly review, the plan's SDR and AE targets and the activity reports now credit a touch only to the account's current AE or SDR (Sales) or partner AE or SDR (Partnerships). Touches on accounts nobody owns, or with no account, show as Unassigned. Past periods recompute against today's owners, so the quarter's totals move. Every list shows the account owner and why a row counts."
_PARTNER = "In Partnerships, your touches count on the partner accounts where you are the partner AE or SDR today. Touches on accounts nobody owns show as Unassigned, and past periods follow today's partner owners."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "partner": _PARTNER}
_SIMULATIONS = {"rep-touch-owners": ["ae", "sdr"], "admin-touch-owners": ["admin"], "partner-touch-owners": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Touches count on accounts you own', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
