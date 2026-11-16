"""Event results: goals per event, their history, the stored last-edition review, and the events.review slot (OFF) (16 Nov, Events E5).

Revision ID: 628
Revises: 625
Create Date: 2026-11-16

Three new tables, nothing backfilled; every row carries a workspace (default Sales). One Studio slot, events.review (an agent), ships OFF with no agent ID.
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "628"
down_revision = "625"
branch_labels = None
depends_on = None
SLOT = "events.review"


def _uuid(name: str, *extra, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *extra, **kw)


def upgrade() -> None:
    op.create_table(
        "event_goals",
        _uuid("id", primary_key=True),
        _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("meetings", sa.Integer(), nullable=True),
        sa.Column("demos", sa.Integer(), nullable=True),
        sa.Column("pipeline_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("pipeline_currency", sa.String(3), nullable=True),
        sa.Column("cost_target", sa.Numeric(12, 2), nullable=True),
        sa.Column("cost_currency", sa.String(3), nullable=True),
        _uuid("updated_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "workspace", name="uq_event_goals_event"),
    )
    op.create_table(
        "event_goal_history",
        _uuid("id", primary_key=True),
        _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("text", sa.Text(), nullable=False),
        _uuid("by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_event_goal_history_event_id", "event_goal_history", ["event_id"])
    op.create_table(
        "event_reviews",
        _uuid("id", primary_key=True),
        _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        _uuid("reviewed_event_id", sa.ForeignKey("events.id", ondelete="SET NULL"), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("vs_goal", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("what_worked", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("what_didnt", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("recommendation", sa.String(16), nullable=True),
        sa.Column("reasons", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("next_year_notes", sa.Text(), nullable=True),
        _uuid("run_id", sa.ForeignKey("studio_run_log.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "workspace", name="uq_event_reviews_event"),
    )
    op.get_bind().execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"key": SLOT})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = :key"), {"key": SLOT})
    op.drop_table("event_reviews")
    op.drop_table("event_goal_history")
    op.drop_table("event_goals")
