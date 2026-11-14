"""What's new: the Weekly Sales Review screen for Rakesh and John (14 Nov).

Revision ID: 466
Revises: 465
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent from Build (the next free one on the train).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "466"
down_revision = "465"
branch_labels = None
depends_on = None

VERSION = "v4.97-review"
_ADMIN = (
    "New in Insights: Sales review, for Rakesh and John (the right to open it is 'See the weekly sales review' in Settings, held only by the CEO and the Head of Sales). It has a Weekly and a Monthly view and a "
    "window you pick once and it remembers: last 7 days, last 5 business days or last week (Monday to Sunday). It shows each rep's week (calls and connect rate, emails and replies, LinkedIn, conversations, meetings booked) "
    "with the Sales Plan's weekly qualified-meeting target beside it, then the deals most likely to close, ranked by how each is going with the reasons on every row, the rest of the pipeline per AE against the stage limits "
    "(in calendar days), and how fast deals move from demo done to qualified lead and on to POC agreed. The rep numbers are the ones Analytics shows for the same days, and each opens its list. LinkedIn replies are not recorded yet, "
    "so conversations leave them out for now."
)
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-sales-review": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The weekly sales review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
