"""Control panel: an experiment can have a name, the page groups it compares and a CRM measure (A2-3).

Revision ID: 725
Revises: 724
Create Date: 2026-11-17

Three nullable or defaulted columns on mp_experiment, no backfill: the experiments already there keep reading as before. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "725"
down_revision = "724"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mp_experiment", sa.Column("name", sa.String(200), nullable=True))
    op.add_column("mp_experiment", sa.Column("groups", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("mp_experiment", sa.Column("crm_measure", sa.String(60), nullable=True))


def downgrade() -> None:
    op.drop_column("mp_experiment", "crm_measure")
    op.drop_column("mp_experiment", "groups")
    op.drop_column("mp_experiment", "name")
