"""An AE acknowledges the SDR's deal cycle drafts instead of approving them (spec 52).

Revision ID: 256
Revises: 251
Create Date: 2026-11-03

Who acknowledged an SDR's draft and when, on ``deal_cycle_drafts``, and What's new for AEs and SDRs with the AE's simulation.
Nothing that's already there changes: a draft no one has acknowledged reads as not acknowledged.
Numbering: 252 to 255 are reserved for work on hold or in progress elsewhere, so this follows 251, today's head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "256"
down_revision = "251"
branch_labels = None
depends_on = None

VERSION = "v4.24-ack"
_NOTES = {
    "ae": (
        "Your SDR's intro and its follow-ups go from their own inbox, and you're copied. In Review & send they now show as your SDR's: "
        "read it and press Acknowledged. There's nothing to approve, edit, skip or rewrite: that's your SDR's. Acknowledged takes it out of "
        "your queue and keeps it in the deal's history, and the Deal cycle count shows these apart, as to acknowledge."
    ),
    "sdr": (
        "The intro and its follow-ups are yours to approve and send, as before. The deal's AE now acknowledges them rather than approving them, "
        "and your card shows when they've seen it."
    ),
}


def upgrade() -> None:
    op.add_column("deal_cycle_drafts", sa.Column("acknowledged_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("deal_cycle_drafts", sa.Column("acknowledged_at", sa.DateTime(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Acknowledge your SDR''s intro', CAST(:notes AS jsonb), CAST(:sims AS jsonb), CAST(:who AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES),
            "sims": json.dumps(["ae-acknowledge-sdr-intro"]), "who": json.dumps({"ae-acknowledge-sdr-intro": ["ae"]}),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("deal_cycle_drafts", "acknowledged_at")
    op.drop_column("deal_cycle_drafts", "acknowledged_by_id")
