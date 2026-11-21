"""Content > Research (Marketing Phase 1, track D): one keyword set per planned slot, and the three columns a slot (a run created ahead) needs.

Revision ID: 907
Revises: 904
Create Date: 2026-11-21

Schema only, reversible, no backfill, no lock-heavy change:
  * content_sequence_runs gets three NULLable columns (slot_state, publish_on, brief JSONB). A nullable column with no default is a catalogue-only change in PostgreSQL 16, so no table rewrite. Every existing
    run keeps NULL: the old flow is unchanged and nothing reads these until a channel is switched onto the new flow.
  * content_research_sets: new table, one row per slot (unique run_id), cascade-deleted with its run.
  * No What's new row or simulation: What's new is paused until everything ships (Rakesh, 18 Nov).
Number and parent are placeholders; Build renumbers on assembly.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "907"
down_revision = "904"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_sequence_runs", sa.Column("slot_state", sa.String(12), nullable=True))
    op.add_column("content_sequence_runs", sa.Column("publish_on", sa.Date(), nullable=True))
    op.add_column("content_sequence_runs", sa.Column("brief", postgresql.JSONB(), nullable=True))
    op.create_table(
        "content_research_sets",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("run_id", sa.UUID(), sa.ForeignKey("content_sequence_runs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("keywords", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("state", sa.String(12), server_default="suggested", nullable=False),
        sa.Column("min_impressions", sa.Integer(), nullable=True),
        sa.Column("suggested_at", sa.DateTime(), nullable=True),
        sa.Column("suggested_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("content_research_sets")
    op.drop_column("content_sequence_runs", "brief")
    op.drop_column("content_sequence_runs", "publish_on")
    op.drop_column("content_sequence_runs", "slot_state")
