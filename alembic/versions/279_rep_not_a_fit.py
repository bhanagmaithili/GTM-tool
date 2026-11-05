"""Accounts a rep marked Not a fit wait for Annie (P0, 4 Nov): ``rep_not_a_fit``.

A rep marking a whole account Not a fit parks it as any Not a fit does (account_not_a_fit, its prospects rejected and their
steps held, no campaign ended). This row puts it in Annie's "Marked not a fit by reps" tab, where she reassigns it (Not a fit
undone, new owners) or drops it (it stays Not a fit, its owners cleared). Nothing else changes.

Revision ID: 279
Revises: 286
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "279"
down_revision = "286"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rep_not_a_fit",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("not_a_fit_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("account_not_a_fit.id", ondelete="SET NULL")),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("was_ae_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("was_sdr_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decision", sa.String(16)),
        sa.Column("decided_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime()),
    )
    op.create_index("ix_rep_not_a_fit_open", "rep_not_a_fit", ["company_id"], postgresql_where=sa.text("decided_at IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_rep_not_a_fit_open", table_name="rep_not_a_fit")
    op.drop_table("rep_not_a_fit")
