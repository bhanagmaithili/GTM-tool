"""Approved facts: the ID a statement has in the list it was imported from (an import never overwrites a fact that has it).

Revision ID: 725
Revises: 724
Create Date: 2026-11-17

The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "725"
down_revision = "724"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("client_facts", sa.Column("external_id", sa.String(60), nullable=True))
    op.create_index("uq_client_facts_external_id", "client_facts", ["external_id"], unique=True, postgresql_where=sa.text("external_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("uq_client_facts_external_id", table_name="client_facts")
    op.drop_column("client_facts", "external_id")
