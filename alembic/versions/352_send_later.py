"""Send later: approve an email for a time the rep picks (Rakesh, 6 Nov 2026), and its What's new.

Revision ID: 352
Revises: 351
Create Date: 2026-11-06

Two nullable columns without a default (so no table rewrite) and a What's new row. outreach_draft.send_after: placing never picks a slot before it.
deal_cycle_drafts.send_after: the worker sends an approved reply only once it has passed. Nothing existing changes, and no row is written.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "352"
down_revision = "351"
branch_labels = None
depends_on = None

VERSION = "v4.56-send-later"
_REP = (
    "Send later: next to Approve on an email (a prospect email or a deal-cycle reply) there is now Send later. Pick a date and time in your own timezone and it goes then or after, "
    "inside your inbox limits and hours. Every check still runs when it is due, so a Not a fit account, a do not contact or a pause still stops it. Unapprove, or Cancel, takes it back."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-send-later": ["ae", "sdr"]}


def upgrade() -> None:
    op.add_column("outreach_draft", sa.Column("send_after", sa.DateTime(), nullable=True))
    op.add_column("deal_cycle_drafts", sa.Column("send_after", sa.DateTime(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Send later on emails', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("deal_cycle_drafts", "send_after")
    op.drop_column("outreach_draft", "send_after")
