"""Separate marketing AE/SDR on shared accounts + the shared-account marker.

A "shared" account is a regular Account Sourcing account that also has a
Marketing Inbound prospect. It keeps its sourcing AE/SDR and gets its own
marketing AE/SDR. Accounts that are marketing-only keep using the normal
AE/SDR columns as their marketing owners.

Revision ID: 153
Revises: 152
Create Date: 2026-10-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "153"
down_revision = "152"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("marketing_ae_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("companies", sa.Column("marketing_ae_name", sa.String(), nullable=True))
    op.add_column("companies", sa.Column("marketing_ae_email", sa.String(), nullable=True))
    op.add_column("companies", sa.Column("marketing_sdr_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("companies", sa.Column("marketing_sdr_name", sa.String(), nullable=True))
    op.add_column("companies", sa.Column("marketing_sdr_email", sa.String(), nullable=True))
    op.add_column("companies", sa.Column("marketing_shared_at", sa.DateTime(), nullable=True))
    op.create_index("ix_companies_marketing_ae_id", "companies", ["marketing_ae_id"])
    op.create_index("ix_companies_marketing_sdr_id", "companies", ["marketing_sdr_id"])
    op.create_index("ix_companies_marketing_shared_at", "companies", ["marketing_shared_at"])


def downgrade() -> None:
    op.drop_index("ix_companies_marketing_shared_at", table_name="companies")
    op.drop_index("ix_companies_marketing_sdr_id", table_name="companies")
    op.drop_index("ix_companies_marketing_ae_id", table_name="companies")
    for col in ("marketing_shared_at", "marketing_sdr_email", "marketing_sdr_name", "marketing_sdr_id", "marketing_ae_email", "marketing_ae_name", "marketing_ae_id"):
        op.drop_column("companies", col)
