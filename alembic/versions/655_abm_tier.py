"""The ABM tier on accounts (G-04, 16 Nov): companies.abm_tier with its approval stamp and exclusion reason, and the tier log.

Placeholder number: Build renumbers it onto its train. Nothing is backfilled: no account is on the hunt list until a person sets it.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "655"
down_revision = "654"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("abm_tier", sa.String(8)))
    op.add_column("companies", sa.Column("abm_approved_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("companies", sa.Column("abm_approved_at", sa.DateTime))
    op.add_column("companies", sa.Column("abm_excluded_reason", sa.Text))
    op.create_index("ix_companies_abm_tier", "companies", ["abm_tier"], postgresql_where=sa.text("abm_tier IS NOT NULL"))
    op.create_table(
        "abm_tier_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("from_value", sa.String(200)),
        sa.Column("to_value", sa.String(200)),
        sa.Column("reason", sa.Text),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_abm_tier_log_company", "abm_tier_log", ["company_id", "at"])


def downgrade() -> None:
    op.drop_table("abm_tier_log")
    op.drop_index("ix_companies_abm_tier", table_name="companies")
    for column in ("abm_excluded_reason", "abm_approved_at", "abm_approved_by_id", "abm_tier"):
        op.drop_column("companies", column)
