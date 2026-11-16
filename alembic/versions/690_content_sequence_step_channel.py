"""Marketing content sequences: a step may have its own channel, and an Approve step its own approver.

Revision ID: 690
Revises: 672
Create Date: 2026-11-16

Additive and nullable: a step with neither keeps the sequence's channel and approver, so nothing stored changes. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "690"
down_revision = "672"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_sequence_steps", sa.Column("channel", sa.String(120)))
    op.add_column("content_sequence_steps", sa.Column("approver_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))


def downgrade() -> None:
    op.drop_column("content_sequence_steps", "approver_id")
    op.drop_column("content_sequence_steps", "channel")
