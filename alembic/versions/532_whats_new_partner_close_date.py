"""What's new: Partnerships pipeline by close date, partner figure explanations, and the Tools group in the Partnerships menu (Rakesh, 14 Nov).

Revision ID: 532
Revises: 531
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent are Build's to set in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "532"
down_revision = "531"
branch_labels = None
depends_on = None

VERSION = "v5.30-p-close"
_PARTNER = (
    "Partnerships analytics now has Pipeline by close date: the open partner deals whose close date falls in a week, month or quarter (or any date), by partner stage or by AE, "
    "with the deals behind it, soonest first. It counts only partner deals and your partner stages, Identified through Active, and shows how many deals have a close date that has passed or no date at all. "
    "Hover any partner figure on the Pipeline, Analytics and Plan pages to see exactly how it is counted: the partner pipeline cards now describe the partner stages instead of the Sales ones. "
    "Partnerships' menu also has a Tools group now, between Engage and Insights, with the Data room and Pricing."
)
_NOTES = {"ae": _PARTNER, "sdr": _PARTNER, "partner": _PARTNER}
_SIMULATIONS = {"partner-close-date": ["ae", "sdr", "partner"], "partner-tools-group": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships: pipeline by close date and Tools', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
