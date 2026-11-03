"""Mark sent on a connection request, checked by Watchtower (interim, 3 Nov 2026).

Revision ID: 259
Revises: 258
Create Date: 2026-11-03

``linkedin_send_queue.marked_by_rep``: the rep said they'd already sent this connection request, so what Watchtower finds on
LinkedIn decides the step. And What's new for SDRs and AEs. Nothing already queued changes: every item there reads as not marked.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "259"
down_revision = "258"
branch_labels = None
depends_on = None

VERSION = "v4.25-mark-conn"
_LINE = (
    "Already sent a connection request yourself? On its card in Review & send, press Mark sent, and Watchtower confirms it: "
    "if your invitation is already on LinkedIn, the step is done and the campaign moves on. If it isn't there, Watchtower sends the note now."
)
_NOTES = {"sdr": _LINE, "ae": _LINE}


def upgrade() -> None:
    op.add_column("linkedin_send_queue", sa.Column("marked_by_rep", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Mark sent on a connection request', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("linkedin_send_queue", "marked_by_rep")
