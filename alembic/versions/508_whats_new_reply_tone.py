"""What's new: Settings > Outreach has a Reply tone read switch (14 Nov).

Revision ID: 508
Revises: 507
Create Date: 2026-11-14

No schema change: a What's new row only. Number from the Settings session; Build renumbers on assembly.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "508"
down_revision = "507"
branch_labels = None
depends_on = None

VERSION = "v5.19-tone"
_ADMIN = "Settings > Outreach now has a 'Reply tone read' card. One switch turns on the read that tells positive from negative campaign replies for the funnel (off until you turn it on; a rep's own tag always wins). Under it you see how many replies were read in the last 24 hours and how many wait. 'Read replies from the last 60 days' first shows a preview with the count, the cost and a sample, and only 'Run it' queues them."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-reply-tone-switch": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Reply tone read switch", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
