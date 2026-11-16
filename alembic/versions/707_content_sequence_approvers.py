"""Marketing content sequences: a second (optional) approver, and an approver that is a role.

Revision ID: 707
Revises: 706
Create Date: 2026-11-16

Additive: nullable columns and a stage that starts at 0, so every existing sequence behaves as before (one approver). No person is seeded as approver. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "707"
down_revision = "706"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_sequences", sa.Column("approver_role", sa.String(20)))
    op.add_column("content_sequences", sa.Column("second_approver_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("content_sequences", sa.Column("second_approver_role", sa.String(20)))
    op.add_column("content_sequences", sa.Column("approval_stage", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    for col in ("approval_stage", "second_approver_role", "second_approver_id", "approver_role"):
        op.drop_column("content_sequences", col)
