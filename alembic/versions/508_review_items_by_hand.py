"""Action items added by hand in the weekly review, and their due dates (14 Nov).

Revision ID: 508
Revises: 507
Create Date: 2026-11-14

Two nullable-or-defaulted columns on an empty-to-small table. Number and parent from Build.
"""
import sqlalchemy as sa
from alembic import op

revision = "508"
down_revision = "507"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("review_action_items", sa.Column("added_by_hand", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("review_action_items", sa.Column("due_on", sa.Date()))


def downgrade() -> None:
    op.drop_column("review_action_items", "due_on")
    op.drop_column("review_action_items", "added_by_hand")
