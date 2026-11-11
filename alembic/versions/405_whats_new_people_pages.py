"""What's new: a campaign's People tab loads one page at a time, with the true totals (12 Nov).

Revision ID: 402
Revises: 401
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "405"
down_revision = "404"
branch_labels = None
depends_on = None

VERSION = "v4.85-people-pg"
_REP = "A campaign's People tab now loads 100 people at a time, with page buttons at the bottom, so every person in even the biggest campaign can be reached. The numbers on the tab, on the filter pills and in the header now agree: they count everyone in the campaign except people on accounts that were merged or deleted. Search and the filters look at everyone in the campaign, not only the page you are on."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-people-pages": ["ae", "sdr", "partner"], "admin-people-pages": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The People tab on a campaign loads a page at a time', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
