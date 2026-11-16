"""Content pieces: the customer a piece is about and the approved facts it uses.

Revision ID: 660
Revises: 659
Create Date: 2026-11-16

content_pieces gets account_id (a read-only link to a customer account) and fact_ids (a JSON list of client_facts ids). Nothing is backfilled; existing pieces have neither.
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "660"
down_revision = "659"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True))
    op.add_column("content_pieces", sa.Column("fact_ids", sa.dialects.postgresql.JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("content_pieces", "fact_ids")
    op.drop_column("content_pieces", "account_id")
