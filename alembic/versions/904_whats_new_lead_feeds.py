"""What's new: Lead feeds in the Control panel (19 Nov).

Revision ID: 904
Revises: 903
Create Date: 2026-11-19

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "904"
down_revision = "903"
branch_labels = None
depends_on = None

VERSION = "v5.88-leadfeeds"
_NOTES = {
    "admin": "Marketing > Control panel has a new Lead feeds tab. A feed is a sheet that collects leads: pick its integration key, say which sheet columns are email, name, company and so on (or leave it automatic), and the CRM turns every row the sheet sends into a lead in the lead inbox, Marketing side. The tab shows when the last row arrived, how many came today and this week, and every rejected row with its reason. Make the script gives you the sheet's script with the feed's address filled in (the key is never in it). The feed's switch turns its key off in one click. Nothing is sent to anyone; leads wait in the inbox until marketing accepts them.",
    "marketing": "Marketing admins now have a Lead feeds tab in the Control panel: sheets that collect leads (for example LinkedIn lead forms) send their rows to the lead inbox through a feed. Leads from a feed wait in the lead inbox on the Marketing side like any other lead, with the feed's form name. Nothing is sent to anyone.",
}
_SIMULATIONS = {"admin-lead-feeds": ["admin"], "marketing-lead-feeds": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead feeds: a sheet sends its leads to the inbox', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 19), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
