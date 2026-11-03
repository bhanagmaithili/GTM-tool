"""Who a post's author is in the CRM, and what the Intent Tracking Agent said about the post (spec 47.2).

Revision ID: 239
Revises: 238
Create Date: 2026-11-03

New columns and one table only. Sorting posts starts switched off: it spends Studio credits, so it waits for Rakesh's go (47.10).
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "239"
down_revision = "238"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "post_classify_batch",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="sent"),
        sa.Column("post_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("answered", sa.Integer(), nullable=True),
    )
    for name, column in (
        ("crm_company_id", sa.Column("crm_company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)),
        ("crm_status", sa.Column("crm_status", sa.String(16), nullable=True)),
        ("crm_deal_stage", sa.Column("crm_deal_stage", sa.String(32), nullable=True)),
        ("crm_domain", sa.Column("crm_domain", sa.Text(), nullable=True)),
        ("crm_ae", sa.Column("crm_ae", sa.Text(), nullable=True)),
        ("crm_sdr", sa.Column("crm_sdr", sa.Text(), nullable=True)),
        ("crm_matched_at", sa.Column("crm_matched_at", sa.DateTime(), nullable=True)),
        ("seniority", sa.Column("seniority", sa.String(12), nullable=True)),
        ("company_guess", sa.Column("company_guess", JSONB, nullable=True)),
        ("classify_attempts", sa.Column("classify_attempts", sa.Integer(), nullable=False, server_default="0")),
        ("classify_batch_id", sa.Column("classify_batch_id", UUID(as_uuid=True), sa.ForeignKey("post_classify_batch.id", ondelete="SET NULL"), nullable=True)),
        ("routed_at", sa.Column("routed_at", sa.DateTime(), nullable=True)),
    ):
        op.add_column("linkedin_post", column)
    op.create_index("ix_linkedin_post_waiting", "linkedin_post", ["first_seen_at"], postgresql_where=sa.text("classified_at IS NULL"))
    op.add_column("linkedin_watch_settings", sa.Column("classify_on", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("linkedin_watch_settings", "classify_on")
    op.drop_index("ix_linkedin_post_waiting", table_name="linkedin_post")
    for name in ("routed_at", "classify_batch_id", "classify_attempts", "company_guess", "seniority", "crm_matched_at", "crm_sdr", "crm_ae", "crm_domain", "crm_deal_stage", "crm_status", "crm_company_id"):
        op.drop_column("linkedin_post", name)
    op.drop_table("post_classify_batch")
