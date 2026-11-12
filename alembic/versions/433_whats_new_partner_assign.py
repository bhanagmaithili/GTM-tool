"""What's new: partner backlog Assign to AE lists Partnerships first, and a sales AE takes the account into Sales (12 Nov).

Revision ID: 433
Revises: 432
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "433"
down_revision = "432"
branch_labels = None
depends_on = None

VERSION = "v4.89-p-assign"
_ANNIE = 'In the partner backlog, Assign to AE now lists the Partnerships team first, then everyone else. Pick someone from Partnerships and the account stays in Partnerships. Pick a sales AE and the account leaves the partner backlog and goes into the sales backlog, where it waits in Unassigned until an SDR is picked; if that company is already in the sales backlog it is left where it is and the list says so.'
_PARTNER = 'In the partner backlog, Assign to AE now lists the Partnerships team first. Picking someone from Partnerships keeps the account in Partnerships. Picking a sales AE moves the account out of Partnerships into the sales backlog.'
_NOTES = {"annie": _ANNIE, "admin": _ANNIE, "partner": _PARTNER}
_SIMULATIONS = {"annie-partner-backlog-assign": ["annie", "admin"], "partner-backlog-assign": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Assigning partner accounts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
