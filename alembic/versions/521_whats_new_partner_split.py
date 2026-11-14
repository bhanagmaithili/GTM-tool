"""What's new: Partnerships and Sales numbers stay apart (audit 14 Nov, group A).

Revision ID: 521
Revises: 520
Create Date: 2026-11-15

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "521"
down_revision = "520"
branch_labels = None
depends_on = None

VERSION = "v5.21-p-split"
_PARTNER = "Partnerships and Sales now keep their numbers apart. The menu counts on Settings, Training and Inbox follow the workspace you were just in, so you never see Sales counts beside Partnerships. In the partner backlog, Assign to AE offers only the Partnerships team, so a partner account can't be sent into the Sales backlog by a wrong pick. Not a fit or Do not contact set in Partnerships holds only Partnerships campaigns, and a Sales Not a fit no longer holds a Partnerships one. A meeting a Partnerships rep books on a company Sales also works stays in Partnerships."
_SALES = "Nothing changes in how Sales works. The Sales analytics (Funnel, Activity, Accounts, Prospecting, Sourcing and the campaign list) no longer count accounts, people, campaigns or sourcing rows that only Partnerships works."
_NOTES = {"partner": _PARTNER, "admin": _PARTNER + " " + _SALES, "ae": _SALES, "sdr": _SALES}
_SIMULATIONS = {"partner-numbers-stay-apart": ["partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships and Sales numbers stay apart', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
