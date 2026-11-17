"""Content pieces: the publish step (a page or article goes to the website staging copy; a team member deploys it in Framer; the CRM sees it is live).

Revision ID: 737
Revises: 736
Create Date: 2026-11-17

Additive: nullable columns and a state that starts at 'none', so every existing piece behaves as before. The Studio call that moves a piece past 'none' is not built yet.
The number is a placeholder until Build renumbers it onto its train ("renumber by Build").
"""
import sqlalchemy as sa
import sqlalchemy.dialects.postgresql  # noqa: F401
from alembic import op

revision = "737"
down_revision = "736"
branch_labels = None
depends_on = None

_TEXT = {"publish_slug": 120, "publish_meta_title": 120, "publish_meta_description": 320, "publish_target": 80, "publish_key": 36, "framer_item_id": 120}


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("publish_state", sa.String(16), server_default="none", nullable=False))
    for name, size in _TEXT.items():
        op.add_column("content_pieces", sa.Column(name, sa.String(size)))
    for name in ("staging_url", "live_url", "publish_note"):
        op.add_column("content_pieces", sa.Column(name, sa.Text()))
    op.add_column("content_pieces", sa.Column("publish_requested_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("content_pieces", sa.Column("publish_checked_at", sa.DateTime()))


def downgrade() -> None:
    for name in ("publish_checked_at", "publish_requested_by_id", "publish_note", "live_url", "staging_url", *reversed(list(_TEXT)), "publish_state"):
        op.drop_column("content_pieces", name)
