"""A4-3: a Website fix made from an audit finding remembers which finding (content_pieces.finding_id).

Revision ID: 818
Revises: 816
Create Date: 2026-11-17

A nullable column and a partial unique index: at most ONE open (not posted) piece per finding, so asking twice for the same finding makes one piece. Nothing is backfilled. The number is a
placeholder until Build renumbers it onto its train (817 is the sequence-owner What's new placeholder on another branch; Build orders them). Idempotent.
"""
import sqlalchemy as sa
from alembic import op

revision = "818"
down_revision = "816"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE content_pieces ADD COLUMN IF NOT EXISTS finding_id uuid")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_content_pieces_open_finding ON content_pieces (finding_id) WHERE finding_id IS NOT NULL AND status <> 'posted'")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_content_pieces_open_finding")
    op.execute("ALTER TABLE content_pieces DROP COLUMN IF EXISTS finding_id")
