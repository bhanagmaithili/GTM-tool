"""Employee share kit (B14): approved items for staff, and who clicked Copy or I shared it.

Revision ID: 835
Revises: 834
Create Date: 2026-11-17

Two new tables; nothing touched, nothing to backfill, nothing sent. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "835"
down_revision = "834"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "share_kit_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("piece_id", sa.Uuid(), sa.ForeignKey("content_pieces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("campaign", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="live"),
        sa.Column("chat_posted_at", sa.DateTime(), nullable=True),
        sa.Column("chat_posted_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("chat_space_name", sa.String(length=200), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_share_kit_items_status", "share_kit_items", ["status", "created_at"])
    op.create_table(
        "share_kit_clicks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("share_kit_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("team", sa.String(length=24), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_share_kit_clicks_item", "share_kit_clicks", ["item_id", "kind", "team"])


def downgrade() -> None:
    op.drop_index("ix_share_kit_clicks_item", table_name="share_kit_clicks")
    op.drop_table("share_kit_clicks")
    op.drop_index("ix_share_kit_items_status", table_name="share_kit_items")
    op.drop_table("share_kit_items")
