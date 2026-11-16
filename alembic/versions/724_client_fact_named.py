"""Approved facts: a Named / Anonymised flag (an anonymised fact never prints the customer's name).

Revision ID: 724
Revises: 723
Create Date: 2026-11-17

Existing facts stay Named. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "724"
down_revision = "723"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("client_facts", sa.Column("named", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column("client_facts", "named")
