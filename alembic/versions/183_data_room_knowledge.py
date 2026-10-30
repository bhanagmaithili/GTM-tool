"""Team knowledge can hold the Data room: sources whose origin is "dataroom", one per deck, doc or video the Data room's
sheets list, with the text of the file it links to, so Zippy reads what's inside them.

Downgrade deletes those sources (the reader brings them back), then restores the old constraint.

Revision ID: 183
Revises: 182
Create Date: 2026-10-29
"""
from alembic import op

revision = "183"
down_revision = "182"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_knowledge_sources_origin", "knowledge_sources", type_="check")
    op.create_check_constraint("ck_knowledge_sources_origin", "knowledge_sources", "origin IN ('google', 'pdf', 'text', 'dataroom')")


def downgrade() -> None:
    op.execute("DELETE FROM knowledge_sources WHERE origin = 'dataroom'")
    op.drop_constraint("ck_knowledge_sources_origin", "knowledge_sources", type_="check")
    op.create_check_constraint("ck_knowledge_sources_origin", "knowledge_sources", "origin IN ('google', 'pdf', 'text')")
