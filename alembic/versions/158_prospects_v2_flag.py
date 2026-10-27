"""Pilot flag for the rebuilt Prospects list and record pages.

Revision ID: 158
Revises: 157
Create Date: 2026-10-27
"""
from alembic import op

revision = "158"
down_revision = "157"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO feature_flags (key, description)
        VALUES ('prospects_v2', 'Rebuilt Prospects: list, record page, find people and contact enrichment (pilot).')
        ON CONFLICT (key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM feature_flags WHERE key = 'prospects_v2'")
