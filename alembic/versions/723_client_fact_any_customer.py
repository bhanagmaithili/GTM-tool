"""Approved facts: a fact may be about any account, or about a customer that is only a typed name.

Revision ID: 723
Revises: 722
Create Date: 2026-11-17

account_id becomes nullable and customer_name is added (a fact has one or the other). Existing facts keep their account and stay valid.
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "723"
down_revision = "722"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("client_facts", sa.Column("customer_name", sa.String(200), nullable=True))
    op.alter_column("client_facts", "account_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.create_check_constraint("ck_client_facts_customer", "client_facts", "account_id IS NOT NULL OR customer_name IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint("ck_client_facts_customer", "client_facts", type_="check")
    op.execute("DELETE FROM client_facts WHERE account_id IS NULL")
    op.alter_column("client_facts", "account_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.drop_column("client_facts", "customer_name")
