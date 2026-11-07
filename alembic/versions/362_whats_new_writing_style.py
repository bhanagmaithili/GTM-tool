"""What's new: "What the CRM learned from your edits" is now My writing style, and it also learns your habits from what you send (6 Nov).

Revision ID: 362
Revises: 361
Create Date: 2026-11-06

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "362"
down_revision = "361"
branch_labels = None
depends_on = None

VERSION = "v4.67-style"
_REP = "The card in Settings → My outreach inboxes is now called My writing style. As well as habits in how you edit, it now notices habits in what you send: how long your emails, LinkedIn messages and connection notes usually run, how you greet and sign off, and the days and times you usually send. Each is a plain rule that waits for your OK. Only length, greeting and sign-off rules are given to the agent that writes your drafts, and only once you say OK. The days and times are just for you to see."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _REP}
_SIMULATIONS = {"rep-writing-style": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'My writing style', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
