"""Event stand and pass offer: the {{event_stand}} and {{event_pass_offer}} merge fields (E47-1).

Revision ID: 850
Revises: 834
Create Date: 2026-11-18

The number is a placeholder until Build renumbers it onto its train.
"""

import sqlalchemy as sa
from alembic import op

revision = "850"
down_revision = "834"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("stand", sa.String(80), nullable=True))
    op.add_column("events", sa.Column("pass_offer", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("events", "pass_offer")
    op.drop_column("events", "stand")
