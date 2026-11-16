"""Approved facts: what stands in for an anonymised customer ("a UK payroll and HR software provider").

Revision ID: 732
Revises: 731
Create Date: 2026-11-17

Additive and nullable: an anonymised fact without one keeps "a customer". The number is a placeholder until Build renumbers it onto its train (it follows 726, the tip of the facts chain).
"""
import sqlalchemy as sa
from alembic import op

revision = "732"
down_revision = "731"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("client_facts", sa.Column("anonymised_name", sa.String(200)))


def downgrade() -> None:
    op.drop_column("client_facts", "anonymised_name")
