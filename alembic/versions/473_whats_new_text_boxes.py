"""What's new: Designation and Industry are plain text boxes (14 Nov).

Revision ID: 473
Revises: 472
Create Date: 2026-11-14

No schema change: a What's new row only. 472 is the train head at the time; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "473"
down_revision = "472"
branch_labels = None
depends_on = None

VERSION = "v5.15-text-boxes"
_NOTE = "The Designation and Industry filters are now a plain text box each. Type words such as vice president or software, press Enter, and the list narrows to what contains them (VP and SVP count as vice president). The active filter shows as a chip such as Designation contains vice president. The pick list, the counts and Select all are gone, and Accounts no longer filters on a blank industry. The Designation filter is not on the Sequences list (a campaign's People tab has it)."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-filter-text-boxes": ["ae", "sdr", "partner"], "admin-filter-text-boxes": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Designation and Industry are text boxes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
