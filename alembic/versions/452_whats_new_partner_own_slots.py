"""What's new: partner research and re-work wait for their own workflows, never Sales' (12 Nov).

Revision ID: 452
Revises: 451
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "452"
down_revision = "451"
branch_labels = None
depends_on = None

VERSION = "v4.96-p-slots"
_NOTES = {'admin': "Partner research and partner re-work now wait for their own workflows instead of borrowing Sales'. Until an admin has set up partner.research (its webhook) and switched on partner.rework in Settings > Agents & Workflows, Partnerships' research runs and re-work requests wait, and the Partner sourcing page says so. Nothing is sent to Sales' workflows meanwhile, and nothing is lost: the accounts wait and start once they are set up.", 'partner': "Partner sourcing now uses only Partnerships' own research and re-work workflows. If one isn't set up yet, the page says Waiting for the Partnerships research workflow to be set up, and your accounts wait there instead of being researched by Sales' workflow. An admin sets it up in Settings."}
_SIMULATIONS = {'admin-partner-own-slots': ['admin'], 'partner-own-slots': ['partner']}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner workflows wait', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
