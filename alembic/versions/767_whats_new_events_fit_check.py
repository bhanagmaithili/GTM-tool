"""What's new: the event fit check (17 Nov).

Revision ID: 767
Revises: 766
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "767"
down_revision = "766"
branch_labels = None
depends_on = None

VERSION = "v5.74-evfitcheck"
_NOTE = "On an event's Overview, the Fit summary now has one button: Run fit check (Re-run once there is a result). The research agent finds who took part in past editions from the event's name and website and grades the evidence for each company. The CRM then joins its own data to every company (in the CRM, customer, open deal, Tier 1, set aside, Recotap) and works out the verdict itself: Go, Go small or Skip, from thresholds an admin can edit in Settings > Events. The summary shows Beacon's own part in the event as a banner, the gates against the thresholds, the evidence mix and confidence, a Conflicts list where the research and the CRM disagree, the companies with filters, the sources and when it ran. It replaces the old Re-run fit score button; an event with an old fit score still shows it. Your CRM data never goes to the agent. The agent is off until an admin sets it up. It does not add accounts, change a stage or send anything."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-fit-check": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: the fit check', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
