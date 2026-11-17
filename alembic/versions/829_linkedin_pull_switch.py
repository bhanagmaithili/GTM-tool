"""LinkedIn lead form pull switch: lead_automation.linkedin_pull_on (B15-3, 17 Nov 2026), seeded OFF.

Revision ID: 829
Revises: 828
Create Date: 2026-11-17

Off, nothing is pulled. The number is a placeholder: Build re-parents it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "829"
down_revision = "828"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lead_automation", sa.Column("linkedin_pull_on", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("lead_automation", "linkedin_pull_on")
