"""What's new: every outreach domain counts as warmed (Rakesh, 4 Nov: "assume all the outreach domains are already warmed").

Revision ID: 290
Revises: 288
Create Date: 2026-11-04

No schema change: a What's new row only, shipping with the change it describes (gtm/modules/outreach/inboxes.py, already_warmed).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "290"
down_revision = "288"
branch_labels = None
depends_on = None

VERSION = "v4.37-warmed"
_ALL = (
    "A new inbox or alias on an outreach domain now skips the 21-day warm-up and sends from day one. It still ramps up: the week-1 "
    "and week-2 limits, then the inbox cap, as before. Inboxes connected earlier keep their own warm-up."
)
_NOTES = {"ae": _ALL, "sdr": _ALL, "admin": f"{_ALL} The separate Already warmed domains setting is gone: Outreach domains is the one list."}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'New outreach inboxes send from day one', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
