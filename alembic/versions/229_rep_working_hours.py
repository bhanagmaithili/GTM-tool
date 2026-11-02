"""Let an admin set the time zone a rep works in, and let a rep choose any time in Watchtower.

Revision ID: 229
Revises: 228
Create Date: 2026-11-02

Two new columns on linkedin_send_rep. Nothing already there changes, so everyone keeps following their browser's zone.
"""
import sqlalchemy as sa
from alembic import op

revision = "229"
down_revision = "228"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("linkedin_send_rep", sa.Column("timezone_set", sa.String(64), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("any_hours", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("linkedin_send_rep", "any_hours")
    op.drop_column("linkedin_send_rep", "timezone_set")
