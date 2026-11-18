"""Google sync: Search Console rows per page and query (CF-3, 18 Nov).

Revision ID: 888
Revises: 880
Create Date: 2026-11-18

Additive: one table, the top queries of each synced week (aggregated by Google, no person). The number is a placeholder until Build renumbers it onto its train.
"""

import sqlalchemy as sa
from alembic import op

revision = "888"
down_revision = "880"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("marketing_search_queries"):
        return
    op.create_table(
        "marketing_search_queries",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("page_key", sa.String(500), nullable=False),
        sa.Column("query", sa.String(500), nullable=False),
        sa.Column("clicks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("impressions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ctr", sa.Float(), nullable=False, server_default="0"),
        sa.Column("position", sa.Float(), nullable=False, server_default="0"),
        sa.UniqueConstraint("week_start", "page_key", "query", name="uq_marketing_search_queries"),
    )
    op.create_index("ix_marketing_search_queries_week_impr", "marketing_search_queries", ["week_start", "impressions"])


def downgrade() -> None:
    op.drop_table("marketing_search_queries")
