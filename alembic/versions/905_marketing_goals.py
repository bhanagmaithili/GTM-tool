"""Marketing goals with an append-only target history (Phase 1 track B, M-2.5).

Revision ID: 905
Revises: 904
Create Date: 2026-11-21

Two new tables, nothing backfilled, no existing row touched (the Results tiles keep their own targets):
  * mp_goal: one result goal at motion, category or channel level (a check keeps exactly one of motion_id / category / channel_id by level).
  * mp_goal_target: the goal's targets with the date each applies from; append-only (the code refuses updates and deletes).
Renumbered by Build on assembly (train 547): written as 906 on 904; track A (channel setup columns) was not in the train, so this took 905.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "905"
down_revision = "904"
branch_labels = None
depends_on = None


def _uuid(name: str, *extra, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *extra, **kw)


def upgrade() -> None:
    op.create_table(
        "mp_goal",
        _uuid("id", primary_key=True),
        sa.Column("level", sa.String(10), nullable=False),
        _uuid("motion_id", sa.ForeignKey("mp_motion.id", ondelete="CASCADE"), nullable=True),
        sa.Column("category", sa.String(40), nullable=True),
        _uuid("channel_id", sa.ForeignKey("mp_channel.id", ondelete="CASCADE"), nullable=True),
        sa.Column("metric", sa.String(40), nullable=False),
        sa.Column("measured", sa.String(10), nullable=False),
        sa.Column("by_date", sa.Date(), nullable=True),
        _uuid("owner_user_id", sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("red_below", sa.Numeric(5, 1), nullable=False, server_default="50"),
        sa.Column("orange_below", sa.Numeric(5, 1), nullable=False, server_default="75"),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        _uuid("created_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "(level = 'motion' AND motion_id IS NOT NULL AND category IS NULL AND channel_id IS NULL) OR "
            "(level = 'category' AND category IS NOT NULL AND motion_id IS NULL AND channel_id IS NULL) OR "
            "(level = 'channel' AND channel_id IS NOT NULL AND motion_id IS NULL AND category IS NULL)",
            name="ck_mp_goal_level",
        ),
    )
    op.create_index("ix_mp_goal_channel", "mp_goal", ["channel_id"])
    op.create_table(
        "mp_goal_target",
        _uuid("id", primary_key=True),
        _uuid("goal_id", sa.ForeignKey("mp_goal.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target", sa.Numeric(16, 4), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        _uuid("by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_mp_goal_target_goal", "mp_goal_target", ["goal_id", "effective_from"])


def downgrade() -> None:
    op.drop_table("mp_goal_target")
    op.drop_table("mp_goal")
