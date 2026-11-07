"""Deal-cycle email edits are kept for My writing style, and its What's new (6 Nov).

Revision ID: 363
Revises: 362
Create Date: 2026-11-06

Adds rep_style_notes.deal_draft_id: an edit to an email on a deal, kept the same way as prospect drafts, which goes with its draft (ON DELETE CASCADE). No existing data changes.
Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "363"
down_revision = "362"
branch_labels = None
depends_on = None

VERSION = "v4.68-deal-style"
_REP = "My writing style now also learns from how you edit the emails the agent drafts on your deals (intro, notes, follow-ups). The same rule applies: habits show up as plain rules that wait for your OK, only the ones you OK reach the agent, and they are yours alone."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _REP}
_SIMULATIONS = {"rep-deal-style": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.add_column("rep_style_notes", sa.Column("deal_draft_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deal_cycle_drafts.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_rep_style_notes_deal_draft_id", "rep_style_notes", ["deal_draft_id"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Writing style on deal emails', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_rep_style_notes_deal_draft_id", table_name="rep_style_notes")
    op.drop_column("rep_style_notes", "deal_draft_id")
