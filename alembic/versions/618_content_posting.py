"""Content pieces, R2: the asset a piece was posted as, the longer kind names, and the one-time approval links.

Revision ID: 618
Revises: 617
Create Date: 2026-11-16

content_pieces gets asset_id (the marketing_assets row Mark as posted wrote the URL to); the kind and event-kind columns are widened for the new item types;
content_approval_links holds the single-use tokens behind the OFF email-link approval (only the token's id is stored, never the token). Nothing is backfilled.
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "618"
down_revision = "617"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("asset_id", sa.Uuid(), sa.ForeignKey("marketing_assets.id", ondelete="SET NULL"), nullable=True))
    op.alter_column("content_pieces", "kind", type_=sa.String(length=32), existing_nullable=False, existing_server_default="post")
    op.alter_column("content_piece_events", "kind", type_=sa.String(length=24), existing_nullable=False)
    op.create_table(
        "content_approval_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("piece_id", sa.Uuid(), sa.ForeignKey("content_pieces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("approver_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_content_approval_links_piece", "content_approval_links", ["piece_id"])


def downgrade() -> None:
    op.drop_index("ix_content_approval_links_piece", table_name="content_approval_links")
    op.drop_table("content_approval_links")
    op.alter_column("content_piece_events", "kind", type_=sa.String(length=16), existing_nullable=False)
    op.alter_column("content_pieces", "kind", type_=sa.String(length=24), existing_nullable=False, existing_server_default="post")
    op.drop_column("content_pieces", "asset_id")
