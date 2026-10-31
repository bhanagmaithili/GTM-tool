"""The migration's CRM-only jobs (spec 31.4 to 31.7): when the sheets are in, which rep a sheet was theirs, and each account's prospecting plan.

Revision ID: 197
Revises: 196
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "197"
down_revision = "196"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("migration_settings", sa.Column("sheets_in_at", sa.DateTime(), nullable=True))
    op.add_column("migration_settings", sa.Column("tick_until", sa.DateTime(), nullable=True))
    op.add_column("migration_batch", sa.Column("rep_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_migration_batch_job_rep", "migration_batch", ["job_key", "rep_id"])
    op.create_index("ix_migration_change_batch", "migration_change", ["batch_id", "id"], if_not_exists=True)
    op.create_index("ix_migration_unmatched_open", "migration_unmatched_row", ["status", "created_at"])
    op.create_table(
        "migration_account_plan",
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("owner_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("detail", JSONB(), nullable=False, server_default="{}"),
        sa.Column("waits_for_sheet", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(10), nullable=False, server_default="planned"),
        sa.Column("run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("tries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_migration_account_plan_queue", "migration_account_plan", ["status", "mode"])


def downgrade() -> None:
    op.drop_table("migration_account_plan")
    op.drop_index("ix_migration_unmatched_open", table_name="migration_unmatched_row")
    op.drop_index("ix_migration_change_batch", table_name="migration_change", if_exists=True)
    op.drop_index("ix_migration_batch_job_rep", table_name="migration_batch")
    op.drop_column("migration_batch", "rep_id")
    op.drop_column("migration_settings", "tick_until")
    op.drop_column("migration_settings", "sheets_in_at")
