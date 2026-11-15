"""Motion on every account: who set a company's motion, its history, and an index to filter and sort by it (R24 part A, 15 Nov).

Revision ID: 539
Revises: 538
Create Date: 2026-11-15

``companies.motion`` already exists (migration 169); it is now the Sales side's one motion (M1, M2 or M4) and the partner
side's lives on ``company_workspace.motion`` (M3 or M5). ``motion_set_by_id`` is null while a machine (Approve, Account
Backlog assign) set it and holds the person once someone did: a person's value is never overwritten by a machine.
``account_motion_history`` records every change. Nothing is backfilled here (gtm/tools/backfill_account_motion.py, on
Rakesh's word). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "539"
down_revision = "538"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("motion_set_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("companies", sa.Column("motion_set_at", sa.DateTime(), nullable=True))
    op.create_index("ix_companies_motion", "companies", ["motion"])
    op.create_table(
        "account_motion_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False),
        sa.Column("from_motion", sa.String(8), nullable=True),
        sa.Column("to_motion", sa.String(8), nullable=True),
        sa.Column("changed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
    )
    op.create_index("ix_account_motion_history_company", "account_motion_history", ["company_id", "workspace", "changed_at"])


def downgrade() -> None:
    op.drop_index("ix_account_motion_history_company", table_name="account_motion_history")
    op.drop_table("account_motion_history")
    op.drop_index("ix_companies_motion", table_name="companies")
    op.drop_column("companies", "motion_set_at")
    op.drop_column("companies", "motion_set_by_id")
