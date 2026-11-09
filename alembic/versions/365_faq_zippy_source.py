"""Suggestions record who asked Zippy to add them (9 Nov).

Revision ID: 365
Revises: 364
Create Date: 2026-11-09

Two nullable columns on faq_suggestion: added_by (the user who asked Zippy) and added_via ('zippy'). Rows the CRM found itself leave both empty. Number from Deploy's file.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "365"
down_revision = "364"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("faq_suggestion", sa.Column("added_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("faq_suggestion", sa.Column("added_via", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("faq_suggestion", "added_via")
    op.drop_column("faq_suggestion", "added_by")
