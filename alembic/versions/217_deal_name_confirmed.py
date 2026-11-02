"""Remember that someone said a deal's name is right for its account.

Revision ID: 217
Revises: 216
Create Date: 2026-11-01

A deal whose name shows no trace of its account gets flagged (``gtm.modules.deals.name_check``), and a person can say
it's right. This keeps that answer with the name and the account it was given for, so changing either asks again.
Additive and nullable; nothing is backfilled.
"""
import sqlalchemy as sa
from alembic import op

revision = "217"
down_revision = "216"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deals", sa.Column("name_confirmed", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("deals", "name_confirmed")
