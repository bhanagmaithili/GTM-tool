"""When a lead entered Marketing Inbound.

Revision ID: 148
Revises: 147
Create Date: 2026-10-21
"""
import sqlalchemy as sa
from alembic import op

revision = "148"
down_revision = "147"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("companies", "contacts"):
        op.add_column(table, sa.Column("marketing_added_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for table in ("companies", "contacts"):
        op.drop_column(table, "marketing_added_at")
