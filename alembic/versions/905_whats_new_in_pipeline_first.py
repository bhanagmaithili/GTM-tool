"""What's new: In Pipeline comes before Meeting Booked, and Partnerships shows it too (Rakesh's feedback, 19 Nov 2026).

Revision ID: 905
Revises: 904
Create Date: 2026-11-19

No schema change: a What's new row only. Number and parent are Build's to set in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "905"
down_revision = "904"
branch_labels = None
depends_on = None

VERSION = "v6.01-pipeline"
_NOTES = {"ae": 'An account with a deal at Demo scheduled or later now reads In Pipeline, even when its next meeting is booked. Before, the booked meeting won and the account said Meeting Booked, which hid that a real deal was open. An account whose deal is still at Discovery keeps Meeting Booked while the meeting is coming up. Customers and your own decisions (Cold, Not a fit, Do not contact) still come first. Nothing is tagged by hand: it is worked out each time.', "sdr": 'An account with a deal at Demo scheduled or later now reads In Pipeline, even when its next meeting is booked. Before, the booked meeting won and the account said Meeting Booked, which hid that a real deal was open. An account whose deal is still at Discovery keeps Meeting Booked while the meeting is coming up. Customers and your own decisions (Cold, Not a fit, Do not contact) still come first. Nothing is tagged by hand: it is worked out each time.', "partner": 'A partner account with a deal open from the first meeting on now reads In pipeline on its Status card instead of Active. Not a fit and Do not contact still come first, and nothing changes in who Partnerships contacts.', "admin": 'An account with a deal at Demo scheduled or later now reads In Pipeline, even when its next meeting is booked. Before, the booked meeting won and the account said Meeting Booked, which hid that a real deal was open. An account whose deal is still at Discovery keeps Meeting Booked while the meeting is coming up. Customers and your own decisions (Cold, Not a fit, Do not contact) still come first. Nothing is tagged by hand: it is worked out each time. The Status filter on Accounts and Prospects follows the same order.'}
_SIMULATIONS = {"rep-in-pipeline-first": ["ae", "sdr", "partner"], "admin-in-pipeline-first": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'In Pipeline comes first', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
