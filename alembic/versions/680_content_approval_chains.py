"""Content pieces: approval chains per kind (Ask 12).

Revision ID: 680
Revises: 671
Create Date: 2026-11-16

content_pieces gets chain (the steps copied from the setting when the piece is sent for review) and chain_step (which step it is on). Existing pieces have no chain and keep their single
approver. The chains themselves live in the existing Marketing settings row, so no other table changes. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "680"
down_revision = "671"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("chain", sa.dialects.postgresql.JSONB(), nullable=True))
    op.add_column("content_pieces", sa.Column("chain_step", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("content_pieces", "chain_step")
    op.drop_column("content_pieces", "chain")
