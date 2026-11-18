"""What's new: ideas to review, themes to give and ideas to approve show in My day (18 Nov).

Revision ID: 878
Revises: 877
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "878"
down_revision = "877"
branch_labels = None
depends_on = None

VERSION = "v5.99-mydaytodo"
_BASE = "My day is your one to-do list for the Backlog. One item per channel says what to do (Review N new ideas, a channel needs a theme, Approve N accepted ideas), and each opens that channel's Backlog on the right tab. You act there, not in My day; an item closes itself when the work is done. Nothing is sent or posted."
_NOTES = {
    "marketing": _BASE + " Your items are for the channels you own. Review draft items now name the channel and open the piece in Review & send.",
    "marketing_head": _BASE + " You see your own items; open a channel from the Backlog to act on any of them.",
    "admin": _BASE + " Under Backlog, Channel settings, two switches control this: the to-do items (tasks only) and asking the agent for ideas when a channel needs a theme (this spends, so it stays off until you decide). Both are off by default.",
}
_SIMULATIONS = {"marketing-ideas-in-my-day": ["marketing", "marketing_head", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ideas in My day', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
