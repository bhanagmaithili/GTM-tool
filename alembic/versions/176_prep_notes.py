"""Prep notes: a rep's own notes for a call or a meeting, pasted in beside the AI's prep.

They're rows in research_briefs under their own kinds (call_notes, meeting_notes), so the prep's reads never
take a pasted note for a brief, and each paste stays on record. Removing notes marks them 'removed' rather
than deleting them.

Downgrade deletes the pasted notes: the old constraints can't hold them.

Revision ID: 176
Revises: 175
Create Date: 2026-10-28
"""
from alembic import op

revision = "176"
down_revision = "175"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_research_briefs_kind", "research_briefs", type_="check")
    op.drop_constraint("ck_research_briefs_status", "research_briefs", type_="check")
    op.create_check_constraint("ck_research_briefs_kind", "research_briefs", "kind IN ('account', 'prospect', 'call', 'meeting', 'call_notes', 'meeting_notes')")
    op.create_check_constraint("ck_research_briefs_status", "research_briefs", "status IN ('running', 'ready', 'failed', 'removed')")


def downgrade() -> None:
    op.execute("DELETE FROM research_briefs WHERE kind IN ('call_notes', 'meeting_notes') OR status = 'removed'")
    op.drop_constraint("ck_research_briefs_status", "research_briefs", type_="check")
    op.drop_constraint("ck_research_briefs_kind", "research_briefs", type_="check")
    op.create_check_constraint("ck_research_briefs_kind", "research_briefs", "kind IN ('account', 'prospect', 'call', 'meeting')")
    op.create_check_constraint("ck_research_briefs_status", "research_briefs", "status IN ('running', 'ready', 'failed')")
