"""Marker for records moved into Marketing Inbound from event tags (reversible).

Revision ID: 149
Revises: 148
Create Date: 2026-10-21
"""
import sqlalchemy as sa
from alembic import op

revision = "149"
down_revision = "148"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("companies", "contacts"):
        op.add_column(table, sa.Column("marketing_moved_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for table in ("companies", "contacts"):
        op.drop_column(table, "marketing_moved_at")
