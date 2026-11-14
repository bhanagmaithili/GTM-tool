"""Rep tags: when a private tag's owner was first seen deactivated, so it can be removed 30 days later (R13, 14 Nov).

Revision ID: 498
Revises: 497
Create Date: 2026-11-14

475 (What's new) is a placeholder; Build renumbers in landing order.
"""
import sqlalchemy as sa
from alembic import op

revision = "498"
down_revision = "497"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("rep_tags", sa.Column("orphaned_at", sa.DateTime))


def downgrade() -> None:
    op.drop_column("rep_tags", "orphaned_at")
