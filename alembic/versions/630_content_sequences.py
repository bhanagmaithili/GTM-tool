"""Marketing content sequences (S1): a repeating content job as steps, and one run per period.

Revision ID: 630
Revises: 619
Create Date: 2026-11-16

Three new tables, marketing only; nothing existing changes and nothing is backfilled. A run is unique per (sequence, period), so the daily runner can run twice and make
one. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "630"
down_revision = "619"
branch_labels = None
depends_on = None


def _user(name: str) -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.create_table(
        "content_sequences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("channel", sa.String(120)),
        sa.Column("program", sa.String(80)),
        sa.Column("piece_kind", sa.String(32), nullable=False, server_default="post"),
        sa.Column("rhythm", sa.String(10), nullable=False, server_default="weekly"),
        sa.Column("interval_days", sa.Integer()),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        _user("owner_id"),
        _user("approver_id"),
        sa.Column("approved_at", sa.DateTime()),
        _user("approved_by_id"),
        _user("created_by_id"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_content_sequences_status", "content_sequences", ["status"])
    op.create_table(
        "content_sequence_steps",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sequence_id", sa.Uuid(), sa.ForeignKey("content_sequences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("label", sa.String(200)),
        _user("user_id"),
        sa.Column("offset_days", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("sequence_id", "position", name="uq_content_step_position"),
    )
    op.create_table(
        "content_sequence_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sequence_id", sa.Uuid(), sa.ForeignKey("content_sequences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("theme", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("references", sa.Text()),
        sa.Column("piece_id", sa.Uuid(), sa.ForeignKey("content_pieces.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("sequence_id", "period_start", name="uq_content_run_period"),
    )


def downgrade() -> None:
    op.drop_table("content_sequence_runs")
    op.drop_table("content_sequence_steps")
    op.drop_index("ix_content_sequences_status", table_name="content_sequences")
    op.drop_table("content_sequences")
