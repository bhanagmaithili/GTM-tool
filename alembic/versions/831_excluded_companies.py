"""Excluded companies: a standing Sales rule with a reason (competitor, partner-led, other), 17 Nov 2026.

Revision ID: 831
Revises: 830
Create Date: 2026-11-17

One row per excluded company, by domain, so it also covers a company that is not in the CRM yet. ``removed_at`` keeps the history.
``rejected`` holds who the Data tool rejected for it, so removing the exclusion puts back exactly those people. Nothing is seeded:
the first two entries are written by Data on Rakesh's word. The number is a placeholder: Build re-parents it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "831"
down_revision = "830"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "excluded_companies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("domain", sa.String(), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(), nullable=False, server_default=""),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("rejected", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("removed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("removed_at", sa.DateTime()),
        sa.CheckConstraint("code IN ('competitor', 'partner_led', 'other')", name="ck_excluded_companies_code"),
    )
    op.create_index("ix_excluded_companies_domain_live", "excluded_companies", [sa.text("lower(domain)")], unique=True, postgresql_where=sa.text("removed_at IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_excluded_companies_domain_live", table_name="excluded_companies")
    op.drop_table("excluded_companies")
