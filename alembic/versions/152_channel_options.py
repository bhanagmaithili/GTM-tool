"""Editable marketing channel list.

Revision ID: 152
Revises: 151
Create Date: 2026-10-26
"""
import sqlalchemy as sa
from alembic import op

revision = "152"
down_revision = "151"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL = "use the built-in default channels" (see app/services/marketing_origin.py).
    op.add_column("workspace_settings", sa.Column("channel_options", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_settings", "channel_options")
