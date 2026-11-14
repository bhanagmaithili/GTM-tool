"""What's new: Campaigns tab in Sales analytics, the same funnel for every campaign (14 Nov).

Revision ID: 486
Revises: 485
Create Date: 2026-11-14

Rakesh, 14 Nov: for every campaign the same funnel (sent, replies, positive, negative, meetings booked from positive replies), side by side, and the
same per step and per rep with channel. No schema change and no row rewritten: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "486"
down_revision = "485"
branch_labels = None
depends_on = None

VERSION = "v5.17-funnel"
_ADMIN = (
    "New in Sales analytics: a Campaigns tab. Every campaign shows the same funnel side by side: how many were sent, how many replied, how many of those "
    "replies were positive and negative, and how many positive replies led to a meeting booked within 60 days. Click a campaign to see the same funnel for "
    "each of its steps and for each rep and channel, including who makes calls and who doesn't. Click any number to see the people behind it. A rate on "
    "fewer than 20 is marked few. A reply counts as positive or negative by a rep's own tag, or by facts such as an opt-out or a booked meeting; replies "
    "read automatically for tone arrive in a later release, so early numbers are small. There are no open or click numbers."
)
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-campaign-funnel": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Compare campaigns in Sales analytics', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
