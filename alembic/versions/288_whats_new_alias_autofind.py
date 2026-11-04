"""What's new: your Gmail aliases are found for you (Rakesh, 4 Nov: "Alias auto-find").

Revision ID: 288
Revises: 278
Create Date: 2026-11-04

No schema change: a What's new row only. Found aliases are outreach_inbox rows with status "found" (gtm.modules.outreach.alias_find):
they send nothing until the rep turns one on. Caps and the ramp are unchanged.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "288"
down_revision = "278"
branch_labels = None
depends_on = None

VERSION = "v4.37-aliases"
_REP = (
    "Your Gmail aliases on outreach domains now show up by themselves under Settings > My outreach inboxes, marked \"Found in your "
    "Gmail\". Nothing goes from one until you click Use this alias. The CRM looks when you connect your mailbox, and once a day."
)
_ADMIN = f"{_REP} Admins see everyone's found aliases; only the rep turns theirs on."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Your aliases, found for you', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
