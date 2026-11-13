"""LinkedIn suggestions keep what the read showed while the question is open (13 Nov 2026).

Revision ID: 462
Revises: 461
Create Date: 2026-11-13

Three nullable columns, empty on creation. Filled when a suggestion is created, cleared to NULL when the rep answers Yes or No.
460/461/462 are placeholder numbers; Build renumbers.
"""
import sqlalchemy as sa
from alembic import op

revision = "462"
down_revision = "461"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in ("read_name", "read_headline", "read_company"):
        op.add_column("linkedin_suggestion", sa.Column(column, sa.String(200), nullable=True))


def downgrade() -> None:
    for column in ("read_company", "read_headline", "read_name"):
        op.drop_column("linkedin_suggestion", column)
