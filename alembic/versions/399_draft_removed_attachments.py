"""A deal-cycle draft remembers the attachments the rep took off (12 Nov), and What's new.

Revision ID: 399
Revises: 397
Create Date: 2026-11-12

Adds deal_cycle_drafts.removed_attachments (JSONB, nullable, existing rows read as an empty list) and a What's new row. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "399"
down_revision = "397"
branch_labels = None
depends_on = None

VERSION = "v4.81-draftfiles"
_NOTE = "When you edit a nudge email in Review & send, you can now take an attachment off and add files: upload one from your computer, or pick one from the deal's files. What the Attached list shows is exactly what goes: files go as real attachments (up to 25 MB together), and a file you took off stays off even if the nudge is rewritten."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-draft-attachments": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.add_column("deal_cycle_drafts", sa.Column("removed_attachments", postgresql.JSONB(), nullable=True, server_default=sa.text("'[]'::jsonb")))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add and remove attachments on a nudge', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("deal_cycle_drafts", "removed_attachments")
