"""Paid media records: audience, program and ad-platform fields on campaigns, Ad copy links, and the ad action log.

Revision ID: 751
Revises: 750
Create Date: 2026-11-17

The number is a placeholder until Build renumbers it onto its train. Additive only: nullable columns and two new tables; nothing is read or written on an ad platform.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "751"
down_revision = "750"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, kind in (
        ("program", sa.String(40)), ("audience_source", sa.String(120)), ("audience_rule", sa.Text()), ("audience_size", sa.Integer()), ("ad_platform", sa.String(16)),
        ("ad_account_id", sa.String(60)), ("ad_external_id", sa.String(80)), ("ad_status", sa.String(16)), ("ad_status_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("marketing_campaigns", sa.Column(name, kind, nullable=True))
    # The caps an approved budget move set, kept so an ad platform is only written the approved amount, never a cap someone changed afterwards.
    op.add_column("marketing_budget_moves", sa.Column("from_cap_after", sa.Numeric(14, 2), nullable=True))
    op.add_column("marketing_budget_moves", sa.Column("to_cap_after", sa.Numeric(14, 2), nullable=True))
    op.create_table(
        "marketing_campaign_pieces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("piece_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("content_pieces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("linked_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("campaign_id", "piece_id", name="uq_marketing_campaign_pieces"),
    )
    op.create_table(
        "marketing_ad_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("budget_move_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_budget_moves.id", ondelete="SET NULL")),
        sa.Column("new_cap", sa.Numeric(14, 2)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("requested_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("confirmed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_marketing_ad_actions_campaign", "marketing_ad_actions", ["campaign_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_marketing_ad_actions_campaign", table_name="marketing_ad_actions")
    op.drop_table("marketing_ad_actions")
    op.drop_table("marketing_campaign_pieces")
    op.drop_column("marketing_budget_moves", "to_cap_after")
    op.drop_column("marketing_budget_moves", "from_cap_after")
    for name in ("ad_status_at", "ad_status", "ad_external_id", "ad_account_id", "ad_platform", "audience_size", "audience_rule", "audience_source", "program"):
        op.drop_column("marketing_campaigns", name)
