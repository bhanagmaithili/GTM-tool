"""Lead origin on companies and contacts (Marketing Inbound).

Revision ID: 147
Revises: 146
Create Date: 2026-10-21
"""
import sqlalchemy as sa
from alembic import op

revision = "147"
down_revision = "146"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("companies", "contacts"):
        op.add_column(table, sa.Column("lead_origin", sa.String(), nullable=True))
        op.add_column(table, sa.Column("marketing_channel", sa.String(), nullable=True))
        op.create_index(f"ix_{table}_lead_origin", table, ["lead_origin"])


def downgrade() -> None:
    for table in ("companies", "contacts"):
        op.drop_index(f"ix_{table}_lead_origin", table_name=table)
        op.drop_column(table, "marketing_channel")
        op.drop_column(table, "lead_origin")
