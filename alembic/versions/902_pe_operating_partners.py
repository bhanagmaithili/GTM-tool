"""PE operating partners (Marketing, lane 2 row 33): the partner list and its touch log.

Revision ID: 902
Revises: 901
Create Date: 2026-11-18

Two new tables; nothing existing is touched and nothing is seeded. No What's new row (paused). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "902"
down_revision = "901"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_pe_partners",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("firm", sa.String(length=200), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pe_partners_firm", "marketing_pe_partners", ["firm", "name"])
    op.create_table(
        "marketing_pe_touches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("partner_id", sa.Uuid(), sa.ForeignKey("marketing_pe_partners.id", ondelete="CASCADE"), nullable=False),
        sa.Column("touched_on", sa.Date(), nullable=False),
        sa.Column("by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_pe_touches_partner", "marketing_pe_touches", ["partner_id", "touched_on"])


def downgrade() -> None:
    op.drop_index("ix_pe_touches_partner", table_name="marketing_pe_touches")
    op.drop_table("marketing_pe_touches")
    op.drop_index("ix_pe_partners_firm", table_name="marketing_pe_partners")
    op.drop_table("marketing_pe_partners")
