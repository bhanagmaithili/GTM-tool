"""Content > Pieces (Marketing Phase 1, track E): the piece's own call-to-action and editor choice, and the table that will hold its attachments.

Revision ID: 908
Revises: 907
Create Date: 2026-11-21

Schema only, reversible, no backfill, no lock-heavy change:
  * content_pieces gets four NULLable columns with no default (a catalogue-only change in PostgreSQL 16, no table rewrite): cta_text, cta_route, editor (rich | plain; NULL = the channel's setting) and cover_file_id.
    Every existing piece keeps NULL, so the old flow reads and writes exactly what it did.
  * content_piece_files: new, empty table (bytes in Postgres, with sha256, name, type and size), cascade-deleted with its piece. Nothing writes to it until slice E3 (attachments); it is here so track E needs one migration only.
  * No switch, no What's new row (paused since 18 Nov).
Number and parent are placeholders; Build renumbers on assembly.
"""
import sqlalchemy as sa
from alembic import op

revision = "908"
down_revision = "907"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_piece_files",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("piece_id", sa.UUID(), sa.ForeignKey("content_pieces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_content_piece_files_piece", "content_piece_files", ["piece_id", "uploaded_at"])
    op.add_column("content_pieces", sa.Column("cta_text", sa.String(200), nullable=True))
    op.add_column("content_pieces", sa.Column("cta_route", sa.String(500), nullable=True))
    op.add_column("content_pieces", sa.Column("editor", sa.String(8), nullable=True))
    op.add_column("content_pieces", sa.Column("cover_file_id", sa.UUID(), sa.ForeignKey("content_piece_files.id", ondelete="SET NULL"), nullable=True))


def downgrade() -> None:
    op.drop_column("content_pieces", "cover_file_id")
    op.drop_column("content_pieces", "editor")
    op.drop_column("content_pieces", "cta_route")
    op.drop_column("content_pieces", "cta_text")
    op.drop_index("ix_content_piece_files_piece", table_name="content_piece_files")
    op.drop_table("content_piece_files")
