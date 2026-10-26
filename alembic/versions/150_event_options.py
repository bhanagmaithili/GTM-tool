"""Editable shared event list (deal / marketing event dropdowns).

Revision ID: 150
Revises: 149
Create Date: 2026-10-22
"""
import sqlalchemy as sa
from alembic import op

revision = "150"
down_revision = "149"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL = "use the built-in default list" (see app/services/event_options.py).
    op.add_column("workspace_settings", sa.Column("event_options", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_settings", "event_options")
