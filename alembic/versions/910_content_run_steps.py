"""Flexible steps, slice 1 (Marketing Phase 1, track H): one copy of the template steps per run.

Revision ID: 910
Revises: 908
Create Date: 2026-11-21

Schema only, reversible, no backfill:
  * content_run_steps: new table, one row per step of one run (the template step it was copied from, order, on/off, label and the step's person, offset, channel, approver, agent), cascade-deleted with its run.
    Only runs made after this change, on a channel whose new flow is ON, get rows; every existing run has none and reads the sequence's own steps exactly as before.
  * No column is added to an existing table, no seed, no switch, no What's new row (paused until everything ships).
Re-parented by Build on assembly (train 557): 907 > 908 (piece fields, E2, train 556) > 910 (this). The number is kept.
"""
import sqlalchemy as sa
from alembic import op

revision = "910"
down_revision = "908"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_run_steps",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("step_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), sa.ForeignKey("content_sequence_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("label", sa.String(200), nullable=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("offset_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("channel", sa.String(120), nullable=True),
        sa.Column("approver_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agent", sa.String(24), nullable=True),
        sa.UniqueConstraint("run_id", "position", name="uq_content_run_step_position"),
    )
    op.create_index("ix_content_run_steps_run_id", "content_run_steps", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_content_run_steps_run_id", table_name="content_run_steps")
    op.drop_table("content_run_steps")
