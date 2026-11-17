"""What's new: experiments have a name, page groups and a CRM measure (Rakesh, 17 Nov).

Revision ID: 770
Revises: 769
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "770"
down_revision = "769"
branch_labels = None
depends_on = None

VERSION = "v5.86-expgroups"
_NOTES = {
    "admin": "An experiment on the Control panel can now have a name, the page groups it compares and a CRM measure. Give each group a label and a landing page path such as /compare/*, choose Leads by landing page, and the experiment shows how many leads each group brought in during its dates. Test and Partnerships leads are not counted. If the measure is set but cannot be counted yet, it says No source yet instead of zero.",
    "marketing": "Experiment groups are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-experiment-groups": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel experiment groups', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
