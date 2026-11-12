"""What's new: aliases in Partnerships, and a step with no words says so (12 Nov).

Revision ID: 439
Revises: 438
Create Date: 2026-11-12

Rakesh, 12 Nov: aliases must work in Partnerships. The switch that kept them off (aliases_in_partnerships) is no longer read.
No schema change: a What's new row only. Number taken as the next after main's head; Build renumbers if it is taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "439"
down_revision = "438"
branch_labels = None
depends_on = None

VERSION = "v4.96-partnerali"
_STEP = "A campaign step that has no words of its own and is not written by AI now says so on its card, instead of sitting empty. Write the message there or press Regenerate. An empty message cannot be approved."
_PARTNER = (
    "Send-as aliases now work in Partnerships as they do in Sales. Under My outreach inboxes, the aliases Gmail has for your connected mailboxes are found and listed; "
    "press Use this alias to turn one on. " + _STEP
)
_NOTES = {"ae": _STEP, "sdr": _STEP, "partner": _PARTNER, "admin": _PARTNER}
_SIMULATIONS = {"partner-aliases": ["partner", "admin"], "rep-step-no-words": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Aliases in Partnerships, and empty steps say why", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
