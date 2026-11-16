"""Marketing content sequences: a theme request, the words the run's first task asks for.

Revision ID: 692
Revises: 691
Create Date: 2026-11-16

Additive and nullable: a sequence without one keeps the standard theme task wording, so nothing stored changes. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "692"
down_revision = "691"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_sequences", sa.Column("theme_request", sa.Text()))


def downgrade() -> None:
    op.drop_column("content_sequences", "theme_request")
