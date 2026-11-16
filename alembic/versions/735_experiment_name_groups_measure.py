"""Experiments: a name, two comparison groups and a CRM-record measure (W9). All three nullable, additive.

Revision ID: 735
Revises: 734
Create Date: 2026-11-17

The numbers are placeholders until Build renumbers them onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "735"
down_revision = "734"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mp_experiment", sa.Column("name", sa.String(200), nullable=True))
    op.add_column("mp_experiment", sa.Column("groups", postgresql.JSONB(), nullable=True))
    op.add_column("mp_experiment", sa.Column("crm_measure", sa.String(60), nullable=True))


def downgrade() -> None:
    op.drop_column("mp_experiment", "crm_measure")
    op.drop_column("mp_experiment", "groups")
    op.drop_column("mp_experiment", "name")
