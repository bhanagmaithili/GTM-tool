"""What's new: Tier 1 and segment filters on the accounts list, a sequence's results, the meetings list and an event's accounts (G-04, 16 Nov 2026).

Revision ID: 667
Revises: 666
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "667"
down_revision = "666"
branch_labels = None
depends_on = None

VERSION = "v5.40-abmfilters"
_ALL = (
    "You can now narrow four views to the Tier 1 hunt list, or any tier, and to a segment (the account's motion). The Accounts list has an ABM tier filter. A sequence's Results tab, the Meetings list and an event's Accounts tab each have ABM tier and Segment filters, "
    "so you can see replies, meetings and event accounts for the Tier 1 accounts alone. 'Not on the hunt list' and 'Not set' find the accounts without a tier or segment. The filters only change what you see; nothing is sent or changed."
)
_NOTES = {"marketing": _ALL, "admin": _ALL, "sdr": _ALL, "ae": _ALL}
_SIMULATIONS = {"marketing-abm-filters": ["marketing", "admin"], "rep-abm-filters": ["sdr", "ae"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Tier 1 and segment filters', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
