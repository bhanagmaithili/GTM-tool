"""Content pieces: the publish step (a page or article goes to a website preview, then a person promotes it).

Revision ID: 727
Revises: 726
Create Date: 2026-11-17

Additive: nullable columns and a state that starts at 'none', so every existing piece behaves as before. The Studio call that moves a piece past 'none' is not built yet.
The number is a placeholder until Build renumbers it onto its train ("renumber by Build").
"""
import sqlalchemy as sa
import sqlalchemy.dialects.postgresql  # noqa: F401
from alembic import op

revision = "727"
down_revision = "726"
branch_labels = None
depends_on = None

_TEXT = {"publish_slug": 120, "publish_meta_title": 120, "publish_meta_description": 320, "publish_target": 80, "publish_key": 36, "deployment_id": 120}


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("publish_state", sa.String(16), server_default="none", nullable=False))
    for name, size in _TEXT.items():
        op.add_column("content_pieces", sa.Column(name, sa.String(size)))
    for name in ("preview_url", "live_url", "publish_note"):
        op.add_column("content_pieces", sa.Column(name, sa.Text()))
    op.add_column("content_pieces", sa.Column("preview_hostnames", sa.dialects.postgresql.JSONB(), server_default="[]", nullable=False))
    op.add_column("content_pieces", sa.Column("publish_requested_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("content_pieces", sa.Column("promoted_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("content_pieces", sa.Column("promoted_at", sa.DateTime()))


def downgrade() -> None:
    for name in ("promoted_at", "promoted_by_id", "publish_requested_by_id", "preview_hostnames", "publish_note", "live_url", "preview_url", *reversed(list(_TEXT)), "publish_state"):
        op.drop_column("content_pieces", name)
