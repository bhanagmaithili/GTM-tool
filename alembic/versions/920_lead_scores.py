"""Lead scoring: the current score of each inbound lead and the history of how it changed.

Revision ID: 920
Revises: 919
Create Date: 2026-12-02

Additive and reversible: two new tables, nothing else changes. Scoring only sets a band; it sends nothing to any ad platform.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "920"
down_revision = "919"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lead_scores",
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("profile", sa.Integer()),
        sa.Column("activity", sa.Integer(), server_default="0", nullable=False),
        sa.Column("combined", sa.Integer()),
        sa.Column("band", sa.String(20), nullable=False),
        sa.Column("reasons", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("scored_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("ready_at", sa.DateTime()),
        sa.Column("pushed_at", sa.DateTime()),
        sa.Column("pushed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("push_reason", sa.Text()),
    )
    op.create_index("ix_lead_scores_band", "lead_scores", ["band"])
    op.create_table(
        "lead_score_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("profile", sa.Integer()),
        sa.Column("activity", sa.Integer(), nullable=False),
        sa.Column("band", sa.String(20), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_lead_score_history_lead_at", "lead_score_history", ["lead_id", "at"])


def downgrade() -> None:
    op.drop_index("ix_lead_score_history_lead_at", table_name="lead_score_history")
    op.drop_table("lead_score_history")
    op.drop_index("ix_lead_scores_band", table_name="lead_scores")
    op.drop_table("lead_scores")
