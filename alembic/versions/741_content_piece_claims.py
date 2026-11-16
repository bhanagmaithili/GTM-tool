"""Content pieces: the competitor claims a piece (a comparison page) uses.

Revision ID: 741
Revises: 740
Create Date: 2026-11-17

Additive: a JSONB list of claim ids, empty for every existing piece (like fact_ids). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "741"
down_revision = "740"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("claim_ids", postgresql.JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("content_pieces", "claim_ids")
