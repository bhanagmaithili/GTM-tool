"""Partner directories and marketplaces (Marketing, fix-list #10 A10-1): the listings table and its history.

Revision ID: 772
Revises: 771
Create Date: 2026-11-17

Two new tables; nothing touched, nothing to backfill. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "772"
down_revision = "771"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_directory_listings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("listing_url", sa.Text(), nullable=True),
        sa.Column("destination_url", sa.Text(), nullable=True),
        sa.Column("side", sa.String(length=16), nullable=False, server_default="marketing"),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="not_listed"),
        sa.Column("asset_id", sa.Uuid(), sa.ForeignKey("marketing_assets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("piece_id", sa.Uuid(), sa.ForeignKey("content_pieces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(), nullable=True),
        sa.Column("last_check_at", sa.DateTime(), nullable=True),
        sa.Column("last_check_ok", sa.Boolean(), nullable=True),
        sa.Column("check_failed_at", sa.DateTime(), nullable=True),
        sa.Column("last_check_note", sa.String(length=500), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_directory_listings_status", "marketing_directory_listings", ["status", "name"])
    op.create_table(
        "marketing_directory_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("listing_id", sa.Uuid(), sa.ForeignKey("marketing_directory_listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_directory_events_listing", "marketing_directory_events", ["listing_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_directory_events_listing", table_name="marketing_directory_events")
    op.drop_table("marketing_directory_events")
    op.drop_index("ix_directory_listings_status", table_name="marketing_directory_listings")
    op.drop_table("marketing_directory_listings")
