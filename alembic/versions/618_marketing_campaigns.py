"""Marketing campaigns: a goal, a budget cap and a tracked link, that briefs and assets can belong to (M2, item 7; 16 Nov).

Revision ID: 618
Revises: 617
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train. A new table and a nullable campaign_id on marketing_briefs and marketing_assets; no
existing row is touched.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "618"
down_revision = "617"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_campaigns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("campaign_key", sa.String(120), nullable=False),
        sa.Column("goal", sa.Text),
        sa.Column("budget_cap", sa.Numeric(14, 2)),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("starts_on", sa.Date),
        sa.Column("ends_on", sa.Date),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(40), nullable=False, server_default="planned"),
        sa.Column("landing_url", sa.Text),
        sa.Column("utm_source", sa.String(200)),
        sa.Column("utm_medium", sa.String(200)),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("campaign_key", name="uq_marketing_campaigns_campaign_key"),
    )
    for table in ("marketing_briefs", "marketing_assets"):
        op.add_column(table, sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_campaigns.id", ondelete="SET NULL")))
        op.create_index(f"ix_{table}_campaign_id", table, ["campaign_id"])


def downgrade() -> None:
    for table in ("marketing_assets", "marketing_briefs"):
        op.drop_index(f"ix_{table}_campaign_id", table_name=table)
        op.drop_column(table, "campaign_id")
    op.drop_table("marketing_campaigns")
