"""What's new: Watchtower 0.3.9 confirms what the rep sends on LinkedIn from their own screen (5 Nov).

Revision ID: 327
Revises: 326
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "327"
down_revision = "326"
branch_labels = None
depends_on = None

VERSION = "v4.47-wt-read"
_REP = (
    "LinkedIn steps: press Open link (it opens their profile or your conversation and copies the words), paste and send on LinkedIn, and Watchtower 0.3.9 "
    "confirms it from your own screen. The step leaves your queue as soon as it does. Install Watchtower 0.3.9 from Settings > Connections."
)
_ADMIN = (
    "Settings > Agents & Workflows > LinkedIn sending shows each rep's Watchtower monitor (last seen), the minimum 0.3.9 and how many LinkedIn steps "
    "were confirmed today and this week. Group chats are skipped, and conversations with people who aren't prospects are dropped, never stored."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {"rep-linkedin-confirmed": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Watchtower confirms your LinkedIn steps', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
