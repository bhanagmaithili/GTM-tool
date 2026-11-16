"""Control panel CP1f: outside-tool numbers, one row per value with its source and the day it is true for.

Revision ID: 620
Revises: 619
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train. New table only; no existing row is touched.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "620"
down_revision = "619"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mp_metric_value",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("metric_key", sa.String(80), nullable=False),
        sa.Column("motion_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mp_motion.id", ondelete="CASCADE")),
        sa.Column("channel_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mp_channel.id", ondelete="CASCADE")),
        sa.Column("value", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(20)),
        sa.Column("as_of", sa.DateTime, nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("entered_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_mp_metric_value_key_as_of", "mp_metric_value", ["metric_key", "as_of"])


def downgrade() -> None:
    op.drop_index("ix_mp_metric_value_key_as_of", table_name="mp_metric_value")
    op.drop_table("mp_metric_value")
