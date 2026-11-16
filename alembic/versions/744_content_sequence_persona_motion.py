"""Marketing content sequences: the audience (persona) and the marketing motion the Brief agent is told.

Revision ID: 744
Revises: 743
Create Date: 2026-11-17

Additive and nullable: a sequence without them keeps today's behaviour (the Brief agent's default audience, motion "unknown"). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "744"
down_revision = "743"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_sequences", sa.Column("persona", sa.String(300)))
    op.add_column("content_sequences", sa.Column("motion", sa.String(120)))


def downgrade() -> None:
    op.drop_column("content_sequences", "motion")
    op.drop_column("content_sequences", "persona")
