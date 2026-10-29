"""Research briefs: what the AI researched for an account, a prospect, a call or a meeting, with every source it used.

One row per run. The latest ready brief for a subject is the one people read; older ones stay, so a
follow-up call's prep can build on the last call's and nothing a rep relied on disappears. Each brief
keeps its sources (web pages, CRM records, Beacon knowledge), what it cost and who asked for it.

Revision ID: 175
Revises: 174
Create Date: 2026-10-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "175"
down_revision = "174"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_briefs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=True),
        sa.Column("prospect_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=True),
        sa.Column("meeting_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="running"),
        sa.Column("content", postgresql.JSONB(), nullable=True),
        sa.Column("sources", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("searches", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(10, 5), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("requested_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('account', 'prospect', 'call', 'meeting')", name="ck_research_briefs_kind"),
        sa.CheckConstraint("status IN ('running', 'ready', 'failed')", name="ck_research_briefs_status"),
    )
    op.create_index("ix_research_briefs_account", "research_briefs", ["account_id", "kind", sa.text("created_at DESC")])
    op.create_index("ix_research_briefs_prospect", "research_briefs", ["prospect_id", "kind", sa.text("created_at DESC")])
    op.create_index("ix_research_briefs_meeting", "research_briefs", ["meeting_id", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("ix_research_briefs_meeting", table_name="research_briefs")
    op.drop_index("ix_research_briefs_prospect", table_name="research_briefs")
    op.drop_index("ix_research_briefs_account", table_name="research_briefs")
    op.drop_table("research_briefs")
