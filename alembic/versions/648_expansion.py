"""Expansion (Marketing, P-13): milestones on customer accounts, the play card a go-live raises, the change log and the sweep switch.

Revision ID: 648
Revises: 647
Create Date: 2026-11-16

New tables only; nothing existing is touched and nothing is backfilled. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "648"
down_revision = "647"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expansion_milestones",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("happened_on", sa.Date(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False, server_default="manual"),
        sa.Column("deal_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_expansion_milestones_account", "expansion_milestones", ["account_id", "kind"])
    op.create_index("uq_expansion_milestones_deal", "expansion_milestones", ["deal_id", "kind"], unique=True, postgresql_where=sa.text("deal_id IS NOT NULL"))
    op.create_table(
        "expansion_plays",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("milestone_id", sa.Uuid(), sa.ForeignKey("expansion_milestones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="proposed"),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_on", sa.Date(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_expansion_plays_status", "expansion_plays", ["status", "created_at"])
    op.create_index("uq_expansion_plays_milestone", "expansion_plays", ["milestone_id"], unique=True)
    op.create_table(
        "expansion_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("subject_type", sa.String(length=12), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_expansion_events_subject", "expansion_events", ["subject_id", "created_at"])
    op.create_table(
        "expansion_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("auto_sync", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("expansion_settings")
    op.drop_index("ix_expansion_events_subject", table_name="expansion_events")
    op.drop_table("expansion_events")
    op.drop_index("uq_expansion_plays_milestone", table_name="expansion_plays")
    op.drop_index("ix_expansion_plays_status", table_name="expansion_plays")
    op.drop_table("expansion_plays")
    op.drop_index("uq_expansion_milestones_deal", table_name="expansion_milestones")
    op.drop_index("ix_expansion_milestones_account", table_name="expansion_milestones")
    op.drop_table("expansion_milestones")
