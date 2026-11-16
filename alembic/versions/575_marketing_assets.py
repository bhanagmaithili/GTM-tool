"""Marketing assets: the smallest record a post, page, newsletter, community card or share kit can have (M2 phase 0).

Revision ID: 575
Revises: 571
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train (the ads-export migrations 573 and 574 are on another branch, so this is a second head
until then). New table only, no existing row is touched. ``kind`` is free text validated against the workspace picklist marketing_asset.kind.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "575"
down_revision = "574"
branch_labels = None
depends_on = None


def _user() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def upgrade() -> None:
    op.create_table(
        "marketing_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("asset_key", sa.String(120), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("channel", sa.String(120)),
        sa.Column("program", sa.String(200)),
        sa.Column("campaign", sa.String(200)),
        sa.Column("url", sa.Text),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("author_name", sa.String(200)),
        sa.Column("utm_source", sa.String(200)),
        sa.Column("utm_medium", sa.String(200)),
        sa.Column("utm_campaign", sa.String(200)),
        sa.Column("utm_content", sa.String(200)),
        sa.Column("status", sa.String(40), nullable=False, server_default="draft"),
        sa.Column("posted_at", sa.DateTime(timezone=True)),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("asset_key", name="uq_marketing_assets_asset_key"),
        sa.UniqueConstraint("url", name="uq_marketing_assets_url"),
    )
    op.create_index("ix_marketing_assets_kind", "marketing_assets", ["kind"])
    op.create_index("ix_marketing_assets_utm_campaign", "marketing_assets", ["utm_campaign"])


def downgrade() -> None:
    op.drop_index("ix_marketing_assets_utm_campaign", table_name="marketing_assets")
    op.drop_index("ix_marketing_assets_kind", table_name="marketing_assets")
    op.drop_table("marketing_assets")
