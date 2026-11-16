"""Content pieces (Marketing Review and send, R1): a draft of a post, newsletter, page or ad copy, who reviews it, its comments and its history.

Revision ID: 616
Revises: 615
Create Date: 2026-11-16

New tables only, nothing touched, nothing to backfill. Separate from the email-draft tables on purpose: no Sales or Partnerships query can ever see these rows.
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "616"
down_revision = "615"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_pieces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(length=24), nullable=False, server_default="post"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("channel", sa.String(length=120), nullable=True),
        sa.Column("program", sa.String(length=80), nullable=True),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approver_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("posted_url", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_content_pieces_owner", "content_pieces", ["owner_id", "status"])
    op.create_index("ix_content_pieces_approver", "content_pieces", ["approver_id", "status"])
    op.create_table(
        "content_piece_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("piece_id", sa.Uuid(), sa.ForeignKey("content_pieces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_content_piece_events_piece", "content_piece_events", ["piece_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_content_piece_events_piece", table_name="content_piece_events")
    op.drop_table("content_piece_events")
    op.drop_index("ix_content_pieces_approver", table_name="content_pieces")
    op.drop_index("ix_content_pieces_owner", table_name="content_pieces")
    op.drop_table("content_pieces")
