"""What's new: the Backlog page is rebuilt around channels (18 Nov).

Revision ID: 868
Revises: 867
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "868"
down_revision = "867"
branch_labels = None
depends_on = None

VERSION = "v5.99-backlog2"
_BASE = "The Backlog page is rebuilt. Channels are listed on the left, grouped by motion, with what to review and what is up next. Each channel has one Get ideas box, and its ideas sit in three tabs: To review, Up next (in order; the top one is the theme of the next run) and Used & rejected. Nothing is sent or posted."
_NOTES = {
    "marketing": _BASE + " Open My channels to see yours; Accept, Edit or Reject works on the cards of channels you own.",
    "marketing_head": _BASE + " You see All channels and can act on any of them.",
    "admin": _BASE + " You see All channels and can act on any of them; the approval step is under Channel settings.",
}
_SIMULATIONS = {"marketing-backlog-redesign": ["marketing", "marketing_head", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Backlog redesign', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
